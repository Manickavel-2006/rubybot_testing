import pygame
import threading
import math
import time
import sys
import os

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from ruby.ruby_mainframe import Ruby
from utiles.stt import STTConfigurationError
from utiles.tts import RubyTTS


WIDTH, HEIGHT = 1200, 700
FPS = 60

BG_COLOR = (4, 8, 18)
GRID_COLOR = (22, 54, 90)
TITLE_BLUE = (92, 212, 255)
SUBTITLE_GOLD = (230, 198, 88)
LISTENING_BLUE = (70, 190, 255)
SPEAKING_RED = (255, 86, 86)
THINKING_WHITE = (236, 242, 255)
IDLE_GREY = (148, 158, 176)
TEXT_YELLOW = (242, 214, 120)
BOTTOM_WHITE = (232, 238, 255)
BOTTOM_GREY = (170, 178, 196)


def load_hud_font(size, bold=False):
    candidates = [
        "Orbitron",
        "Eurostile",
        "BankGothic Md BT",
        "Bahnschrift",
        "Consolas",
    ]
    for name in candidates:
        path = pygame.font.match_font(name, bold=bold)
        if path:
            return pygame.font.Font(path, size)
    return pygame.font.SysFont("Arial", size, bold=bold)


def draw_glow_circle(surface, center, radius, color, alpha):
    glow = pygame.Surface((radius * 2, radius * 2), pygame.SRCALPHA)
    pygame.draw.circle(glow, (*color, alpha), (radius, radius), radius)
    surface.blit(glow, (center[0] - radius, center[1] - radius))


class HudGrid:

    def __init__(self):
        self.offset = 0.0

    def draw(self, screen, dt):
        spacing = 40
        self.offset = (self.offset + 18 * dt) % spacing

        x = -spacing + int(self.offset)
        while x < WIDTH + spacing:
            pygame.draw.line(screen, GRID_COLOR, (x, 0), (x, HEIGHT), 1)
            x += spacing

        y = -spacing + int(self.offset * 0.7)
        while y < HEIGHT + spacing:
            pygame.draw.line(screen, GRID_COLOR, (0, y), (WIDTH, y), 1)
            y += spacing


class AICore:

    def __init__(self, center):
        self.center = center
        self.outer_angle = 0.0
        self.inner_angle = 0.0
        self.orbit_angle = 0.0
        self.pulse = 0.0

        self.particles = []
        for i in range(24):
            angle = (2 * math.pi * i) / 24
            radius = 112 + (i % 5) * 10
            speed = 0.25 + (i % 7) * 0.06
            self.particles.append([angle, radius, speed])

    def draw(self, screen, color, dt):
        cx, cy = self.center
        self.outer_angle += 0.8 * dt
        self.inner_angle -= 1.2 * dt
        self.orbit_angle += 2.0 * dt
        self.pulse += 2.4 * dt

        pulse_scale = 1.0 + 0.05 * math.sin(self.pulse)
        outer_r = int(90 * pulse_scale)
        middle_r = int(66 * (2.0 - pulse_scale))
        inner_r = 42

        draw_glow_circle(screen, self.center, outer_r + 24, color, 34)

        pygame.draw.circle(screen, color, self.center, outer_r, 2)
        pygame.draw.circle(screen, color, self.center, middle_r, 2)
        pygame.draw.circle(screen, color, self.center, inner_r, 2)

        for i in range(30):
            a = self.outer_angle + i * (2 * math.pi / 30)
            r1 = outer_r + 6
            r2 = outer_r + 14
            x1 = cx + math.cos(a) * r1
            y1 = cy + math.sin(a) * r1
            x2 = cx + math.cos(a) * r2
            y2 = cy + math.sin(a) * r2
            pygame.draw.line(screen, color, (x1, y1), (x2, y2), 1)

        orbit_x = cx + math.cos(self.orbit_angle) * (outer_r + 8)
        orbit_y = cy + math.sin(self.orbit_angle) * (outer_r + 8)
        draw_glow_circle(screen, (int(orbit_x), int(orbit_y)), 10, color, 110)
        pygame.draw.circle(screen, color, (int(orbit_x), int(orbit_y)), 5)

        for p in self.particles:
            p[0] += p[2] * dt
            px = cx + math.cos(p[0]) * p[1]
            py = cy + math.sin(p[0]) * p[1] * 0.72
            pygame.draw.circle(screen, TITLE_BLUE, (int(px), int(py)), 2)

        draw_glow_circle(screen, self.center, 26, color, 100)
        pygame.draw.circle(screen, color, self.center, 11)
        pygame.draw.circle(screen, THINKING_WHITE, self.center, 4)

        # Sweep arc layer.
        for i in range(5):
            start = self.inner_angle - i * 0.14
            end = start + 0.24
            arc_surface = pygame.Surface((370, 370), pygame.SRCALPHA)
            alpha = max(18, 76 - i * 12)
            pygame.draw.arc(arc_surface, (*TITLE_BLUE, alpha), (0, 0, 370, 370), start, end, 2)
            screen.blit(arc_surface, (cx - 185, cy - 185))


class Waveform:

    def __init__(self, center_x, y):
        self.center_x = center_x
        self.y = y
        self.time = 0.0
        self.bar_count = 26
        self.bar_width = 7
        self.gap = 4

    def draw(self, screen, dt, ruby_state):
        self.time += dt
        state = str(ruby_state).strip().lower()
        amp = 7
        if state == "listening":
            amp = 12
        elif state == "speaking":
            amp = 15
        elif state == "thinking":
            amp = 10

        total_width = self.bar_count * self.bar_width + (self.bar_count - 1) * self.gap
        start_x = self.center_x - total_width // 2

        for i in range(self.bar_count):
            phase = self.time * 6.0 + i * 0.33
            height = int(6 + abs(math.sin(phase) + 0.4 * math.sin(phase * 1.7)) * amp)
            x = start_x + i * (self.bar_width + self.gap)
            y = self.y - height // 2
            rect = pygame.Rect(x, y, self.bar_width, height)
            pygame.draw.rect(screen, TEXT_YELLOW, rect, border_radius=2)


class RubyWorker(threading.Thread):

    def __init__(self, ruby, conversation_history, conversation_lock):
        super().__init__(daemon=True)
        self.ruby = ruby
        self.running = True
        self.conversation_history = conversation_history
        self.conversation_lock = conversation_lock

    def _generate_response_then_speak(self, user_input: str):
        """Generate response first and return deferred speech text."""
        original_tts = self.ruby.tts.text_to_speech
        pending_speech = {"text": None}

        def capture_tts(text):
            pending_speech["text"] = text

        try:
            # Capture the speech text so we can display response before playback.
            self.ruby.tts.text_to_speech = capture_tts
            response = self.ruby.speak(user_input)
        finally:
            self.ruby.tts.text_to_speech = original_tts

        return response, pending_speech["text"], original_tts

    def _push_message(self, speaker, text):
        if not text:
            return
        clean_text = str(text).strip()
        if not clean_text:
            return
        with self.conversation_lock:
            self.conversation_history.append({"role": speaker, "text": clean_text})

    def run(self):
        try:
            lang = self.ruby.tts.get_current_language()
        except Exception:
            lang = "en-IN"

        self.ruby.tts = RubyTTS(language=lang)

        while self.running:
            try:
                user_input = self.ruby.listen()
                if user_input:
                    self._push_message("USER", user_input)
                    response, deferred_text, tts_func = self._generate_response_then_speak(user_input)
                    self._push_message("RUBY", response)
                    if deferred_text:
                        previous_state = self.ruby.ruby_state
                        self.ruby.ruby_state = "Speaking"
                        try:
                            tts_func(deferred_text)
                        finally:
                            self.ruby.ruby_state = "idle" if previous_state != "Error" else previous_state
            except STTConfigurationError as e:
                self.ruby.ruby_state = "Error"
                self.ruby.last_error = str(e)
                print(e)
                self._push_message("RUBY", f"Voice configuration error: {e}")
                self.running = False
            except Exception as e:
                print("Ruby error:", e)
                self._push_message("RUBY", f"Runtime error: {e}")
                time.sleep(1)

    def stop(self):
        self.running = False


def state_to_ui(ruby_state):
    state = str(ruby_state).strip().lower()
    if state == "listening":
        return LISTENING_BLUE, "LISTENING..."
    if state == "speaking":
        return SPEAKING_RED, "SPEAKING..."
    if state == "thinking":
        return THINKING_WHITE, "THINKING..."
    if state == "error":
        return SPEAKING_RED, "ERROR"
    return IDLE_GREY, "IDLE"


def draw_title(screen, title_font, subtitle_font):
    title_text = "RUBY BOT"
    title = title_font.render(title_text, True, TITLE_BLUE)
    glow = title_font.render(title_text, True, (30, 106, 170))

    title_x = WIDTH // 2 - title.get_width() // 2
    screen.blit(glow, (title_x + 2, 34))
    screen.blit(title, (title_x, 32))

    subtitle_text = "ADMISSION ASSISTANT"
    subtitle = subtitle_font.render(subtitle_text, True, SUBTITLE_GOLD)
    subtitle_x = WIDTH // 2 - subtitle.get_width() // 2
    screen.blit(subtitle, (subtitle_x, 94))


def draw_bottom_section(screen, dept_font, college_font):
    dept = dept_font.render(
        "Dept of Artificial Intelligence and Data Science",
        True,
        BOTTOM_WHITE,
    )
    college = college_font.render(
        "St. Joseph's Institute of Technology",
        True,
        BOTTOM_GREY,
    )

    y_top = HEIGHT - 96
    x_dept = WIDTH // 2 - dept.get_width() // 2
    x_college = WIDTH // 2 - college.get_width() // 2

    screen.blit(dept, (x_dept, y_top))
    screen.blit(college, (x_college, y_top + 34))

    # Minimal HUD corner brackets.
    left = x_dept - 30
    right = x_dept + dept.get_width() + 30
    top = y_top - 12
    bottom = y_top + 66
    c = GRID_COLOR

    pygame.draw.line(screen, c, (left, top), (left + 20, top), 2)
    pygame.draw.line(screen, c, (left, top), (left, top + 20), 2)
    pygame.draw.line(screen, c, (right, top), (right - 20, top), 2)
    pygame.draw.line(screen, c, (right, top), (right, top + 20), 2)
    pygame.draw.line(screen, c, (left, bottom), (left + 20, bottom), 2)
    pygame.draw.line(screen, c, (left, bottom), (left, bottom - 20), 2)
    pygame.draw.line(screen, c, (right, bottom), (right - 20, bottom), 2)
    pygame.draw.line(screen, c, (right, bottom), (right, bottom - 20), 2)


def wrap_text(font, text, max_width):
    words = text.split()
    if not words:
        return [""]

    lines = []
    current = words[0]
    for word in words[1:]:
        candidate = current + " " + word
        if font.size(candidate)[0] <= max_width:
            current = candidate
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return lines


def build_conversation_lines(convo_font, messages, text_area_w):
    lines = []
    for message in messages:
        role = message.get("role", "RUBY")
        text = message.get("text", "")
        prefix = f"{role}: "
        prefix_w = convo_font.size(prefix)[0]
        wrapped = wrap_text(convo_font, text, max(50, text_area_w - prefix_w - 8))
        for idx, part in enumerate(wrapped):
            if idx == 0:
                lines.append((prefix, part))
            else:
                lines.append((" " * len(prefix), part))
    return lines


def draw_conversation_box(screen, hud_font, convo_font, messages, scroll_offset):
    box_w = 900
    box_h = 120
    box_x = WIDTH // 2 - box_w // 2
    box_y = HEIGHT - 240

    panel = pygame.Surface((box_w, box_h), pygame.SRCALPHA)
    panel.fill((8, 18, 34, 168))
    screen.blit(panel, (box_x, box_y))

    border_color = (82, 182, 255)
    pygame.draw.rect(screen, border_color, (box_x, box_y, box_w, box_h), 1)

    # HUD corner accents.
    d = 16
    pygame.draw.line(screen, border_color, (box_x, box_y), (box_x + d, box_y), 2)
    pygame.draw.line(screen, border_color, (box_x, box_y), (box_x, box_y + d), 2)
    pygame.draw.line(screen, border_color, (box_x + box_w, box_y), (box_x + box_w - d, box_y), 2)
    pygame.draw.line(screen, border_color, (box_x + box_w, box_y), (box_x + box_w, box_y + d), 2)
    pygame.draw.line(screen, border_color, (box_x, box_y + box_h), (box_x + d, box_y + box_h), 2)
    pygame.draw.line(screen, border_color, (box_x, box_y + box_h), (box_x, box_y + box_h - d), 2)
    pygame.draw.line(screen, border_color, (box_x + box_w, box_y + box_h), (box_x + box_w - d, box_y + box_h), 2)
    pygame.draw.line(screen, border_color, (box_x + box_w, box_y + box_h), (box_x + box_w, box_y + box_h - d), 2)

    title = hud_font.render("CONVERSATION", True, border_color)
    screen.blit(title, (box_x + 12, box_y + 8))

    line_h = 18
    draw_y = box_y + 32
    text_area_w = box_w - 22
    text_area_h = box_h - 38
    visible_line_count = max(1, text_area_h // line_h)

    packed_lines = build_conversation_lines(convo_font, messages, text_area_w)
    max_scroll = max(0, len(packed_lines) - visible_line_count)
    scroll_offset = max(0, min(scroll_offset, max_scroll))

    visible_lines = packed_lines[scroll_offset : scroll_offset + visible_line_count]
    for prefix, part in visible_lines:
        prefix_surface = convo_font.render(prefix, True, (140, 214, 255))
        text_surface = convo_font.render(part, True, (225, 236, 255))
        screen.blit(prefix_surface, (box_x + 12, draw_y))
        screen.blit(text_surface, (box_x + 12 + prefix_surface.get_width(), draw_y))
        draw_y += line_h

    return max_scroll


def main():
    pygame.init()
    screen = pygame.display.set_mode((WIDTH, HEIGHT))
    pygame.display.set_caption("RUBY BOT")
    clock = pygame.time.Clock()

    title_font = load_hud_font(74, bold=True)
    subtitle_font = load_hud_font(24)
    status_font = load_hud_font(28)
    hud_font = load_hud_font(16, bold=True)
    convo_font = load_hud_font(16)
    dept_font = load_hud_font(24)
    college_font = pygame.font.SysFont("Arial", 19)

    ruby = Ruby()
    conversation_history = []
    conversation_lock = threading.Lock()
    scroll_offset = 0
    last_message_count = 0

    worker = RubyWorker(ruby, conversation_history, conversation_lock)
    worker.start()

    center = (WIDTH // 2, int(HEIGHT * 0.38))
    grid = HudGrid()
    core = AICore(center)
    waveform = Waveform(WIDTH // 2, center[1] + 150)

    running = True
    while running:
        dt = clock.tick(FPS) / 1000.0

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.MOUSEWHEEL:
                # Mouse wheel up -> older lines, down -> newer lines.
                scroll_offset -= event.y

        core_color, status_text = state_to_ui(ruby.ruby_state)

        screen.fill(BG_COLOR)
        grid.draw(screen, dt)
        draw_title(screen, title_font, subtitle_font)
        core.draw(screen, core_color, dt)

        status_surface = status_font.render(status_text, True, TEXT_YELLOW)
        status_x = WIDTH // 2 - status_surface.get_width() // 2
        status_y = center[1] + 112
        screen.blit(status_surface, (status_x, status_y))

        waveform.draw(screen, dt, ruby.ruby_state)

        with conversation_lock:
            messages = list(conversation_history)

        if len(messages) != last_message_count:
            # Auto-scroll to newest messages whenever new content arrives.
            text_area_w = 900 - 22
            all_lines = build_conversation_lines(convo_font, messages, text_area_w)
            visible_line_count = max(1, (120 - 38) // 18)
            scroll_offset = max(0, len(all_lines) - visible_line_count)
            last_message_count = len(messages)

        max_scroll = draw_conversation_box(screen, hud_font, convo_font, messages, scroll_offset)
        scroll_offset = max(0, min(scroll_offset, max_scroll))

        draw_bottom_section(screen, dept_font, college_font)

        pygame.display.flip()

    worker.stop()
    pygame.quit()


if __name__ == "__main__":
    main()