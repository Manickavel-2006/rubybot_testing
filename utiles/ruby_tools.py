# Ruby Core Agent Tools 

from langchain.tools import BaseTool
from pydantic import PrivateAttr
import os
import json
import webbrowser
from urllib.parse import quote_plus


def play_youtube_video(query: str) -> str:
    """Open a YouTube search for the query in Chrome (with fallback to default browser)."""
    search_query = quote_plus(query)
    url = f"https://www.youtube.com/results?search_query={search_query}"

    # Try Chrome explicitly first.
    chrome_paths = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ]

    for chrome_path in chrome_paths:
        if os.path.exists(chrome_path):
            webbrowser.get(f'"{chrome_path}" %s').open(url)
            return "Opening YouTube in Chrome."

    # Fallback: open in the system default browser.
    webbrowser.open(url)
    return "Opening YouTube in browser."


def play_college_video(name: str) -> str:
    """Open a predefined college video link in Chrome."""
    json_path = os.path.join(os.path.dirname(__file__), "video_links.json")
    
    try:
        with open(json_path, "r") as f:
            video_links = json.load(f)
        
        # Normalize input: convert to lowercase and replace spaces with underscores
        normalized_name = name.lower().strip().replace(" ", "_")
        
        # Try exact match first
        if normalized_name in video_links:
            url = video_links[normalized_name]
            webbrowser.open(url)
            return f"Opening {normalized_name} video in Chrome."
        
        # Try partial match if exact match fails
        for key in video_links.keys():
            if normalized_name in key or key in normalized_name:
                url = video_links[key]
                webbrowser.open(url)
                return f"Opening {key} video in Chrome."
        
        return f"Video not found. Available videos: {', '.join(video_links.keys())}"
    except FileNotFoundError:
        return "Video links file not found"
    except json.JSONDecodeError:
        return "Error reading video links file"



class YouTubeVideoPlayerTool(BaseTool):
    name: str = "youtube_video_player"
    description: str = (
        "Searches YouTube for the given query and opens the search results in Chrome. "
        "Use this tool when the user asks to play or search for a video on YouTube."
    )


    _ruby = PrivateAttr()
    def __init__(self, ruby):
        super().__init__()
        self._ruby = ruby

    def _run(self, query: str) -> str:
        """
        Args:
            query (str): The search query for the video.
        """
        self._ruby.ruby_state = "Searching Video"
        result = play_youtube_video(query)
        self._ruby.ruby_state = "idle"
        return result

class CollegeVideoTool(BaseTool):
    name: str = "college_video_player"
    description: str = (
        "Plays predefined college videos like admission, campus tour, placement, college intro. "
        "Use this tool when the user asks to play specific college-related videos."
    )

    _ruby = PrivateAttr()
    def __init__(self, ruby):
        super().__init__()
        self._ruby = ruby

    def _run(self, name: str) -> str:
        """
        Args:
            name (str): The name of the college video to play (e.g., 'admission', 'campus_tour').
        """
        self._ruby.ruby_state = "Opening Video"
        result = play_college_video(name)
        self._ruby.ruby_state = "idle"
        return result

class GetAvailableLanguagesTool(BaseTool):
    name: str = "get_available_languages"
    description: str = (
        "Returns a list of all language IDs currently supported by the system's "
        "text-to-speech and speech-to-text engines. "
        "Use this tool before attempting a language switch or when the user asks "
        "which languages are supported."
    )


    _ruby = PrivateAttr()
    def __init__(self, ruby):
        super().__init__()
        self._ruby = ruby

    def _run(self) -> list[str]:
        # Return the list of supported languages
        return self._ruby.tts.get_supported_languages()

class SwitchLanguageTool(BaseTool):
    name: str  = "switch_language"
    description: str = (
        "Switches the assistant's active language for both speech recognition "
        "and speech synthesis. "
        "Input must be a valid language ID obtained from the available languages list. "
        "Do not guess language IDs. "
        "Always verify availability before calling this tool."
    )


    _ruby = PrivateAttr()
    def __init__(self, ruby):
        super().__init__()
        self._ruby = ruby

    def _run(self, language: str) -> str:
        # Update the Ruby state to switching language
        self._ruby.ruby_state = "switching_language"
        # Update the tts and stt language
        self._ruby.tts.update_language(language)
        self._ruby.stt.update_language(language)
        # Update the Ruby state to idle
        self._ruby.ruby_state = "idle"
        return f"Switched to {language}"
