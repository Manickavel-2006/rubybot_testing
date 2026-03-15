from langchain_groq import ChatGroq
from langchain_core.messages import HumanMessage, SystemMessage
from dotenv import load_dotenv
import sys
import os
import re

# Ensure utils can be imported by adding parent directory to path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from utiles.tts import RubyTTS
from utiles.stt import RubySTT, STTConfigurationError
from utiles.prompt import system_prompt
from utiles.ruby_rag import RubyRAG
from utiles.ruby_tools import (
    YouTubeVideoPlayerTool,
    CollegeVideoTool,
    GetAvailableLanguagesTool,
    SwitchLanguageTool,
)
from utiles.toolbox import (
    calculator,
    arduino_serial_communication,
)
load_dotenv()


class Ruby:
    """
    Ruby Mainframe Class.

    This class serves as the central brain of the Ruby assistant. 
    It integrates Speech-to-Text (STT), Text-to-Speech (TTS), and the LangChain 
    agent logic to handle user interactions and tool execution.
    """
    def __init__(self, tts=None, model="llama-3.3-70b-versatile", system_prompt=system_prompt, tools=[], stt=None):
        """
        Initialize the Ruby agent.

        Args:
            tts: RubyTTS instance (optional).
            model: Name of the Groq model to use (default: "llama-3.3-70b-versatile").
            system_prompt: System instructions for the agent.
            tools: List of additional tools.
            stt: RubySTT instance (optional).
        """
        self.model_name = model
        self.ruby_state = "idel"
        self.last_error = ""
        self.system_prompt = system_prompt
        
        # Combine default built-in tools with any extra tools provided
        self.tools = [
                        YouTubeVideoPlayerTool(self),   # Tool for playing YouTube videos
                        CollegeVideoTool(self),         # Tool for playing predefined college videos
                        GetAvailableLanguagesTool(self), # Tool to check supported languages
                        SwitchLanguageTool(self),       # Tool to switch active language
                        calculator,                     # Basic calculator
                        arduino_serial_communication,   # Hardware control tool
                    ] + tools

        # Initialize TTS (Text-to-Speech)
        if tts is None:
            self.tts = RubyTTS()
        else:
            self.tts = tts
            
        # Initialize STT (Speech-to-Text)
        if stt is None:
            self.stt = RubySTT()
        else:
            self.stt = stt

        self.system_prompt = system_prompt
        # Initialize conversation history with the system prompt
        self.chat_history = {"messages": [SystemMessage(content=self.system_prompt)]}
        self.max_history_messages = 24
        
        # Initialize RAG system for document-based question answering
        self.rag = RubyRAG()
        
        # Create the Groq LLM and bind tools to it
        # Use plain chat responses for stability; tool calls are routed locally.
        self.llm = ChatGroq(
            model=self.model_name,
            temperature=0.3
        )

    def _get_tool(self, tool_name: str):
        for tool in self.tools:
            if getattr(tool, "name", "") == tool_name:
                return tool
        return None

    def _try_handle_language_switch(self, user_input: str) -> str | None:
        lower = user_input.lower()
        tool = self._get_tool("switch_language")
        if tool is None:
            return None

        if "tamil" in lower:
            tool.invoke({"language": "ta-IN"})
            return "Switched to Tamil. I will continue in Tamil."
        if "malayalam" in lower:
            tool.invoke({"language": "ml-IN"})
            return "Switched to Malayalam. I will continue in Malayalam."
        if "english" in lower:
            tool.invoke({"language": "en-IN"})
            return "Switched to English. I will continue in English."
        return None

    def _try_handle_video_request(self, user_input: str) -> str | None:
        lower = user_input.lower().strip()
        is_video_request = (
            "youtube" in lower
            or "video" in lower
            or "play" in lower and ("show" in lower or "watch" in lower)
        )
        if not is_video_request:
            return None

        college_tool = self._get_tool("college_video_player")
        youtube_tool = self._get_tool("youtube_video_player")

        if college_tool is not None:
            if "admission" in lower:
                return str(college_tool.invoke({"name": "admission"}))
            if "campus" in lower:
                return str(college_tool.invoke({"name": "campus_tour"}))
            if "intro" in lower or "introduction" in lower:
                return str(college_tool.invoke({"name": "college_intro"}))

        if youtube_tool is None:
            return "Video tool is not available right now."

        query = lower
        for token in ["play", "video", "youtube", "please", "can you", "could you", "show", "watch"]:
            query = query.replace(token, " ")
        query = " ".join(query.split())
        if not query:
            query = user_input.strip()

        return str(youtube_tool.invoke({"query": query}))

    def _route_local_tools(self, user_input: str) -> str | None:
        """Handle known actions locally so model-side tool calling cannot fail."""
        try:
            language_reply = self._try_handle_language_switch(user_input)
            if language_reply:
                return language_reply

            video_reply = self._try_handle_video_request(user_input)
            if video_reply:
                return video_reply
        except Exception as e:
            print(f"Tool routing error: {e}")
            return "I could not run that tool now. Please try again."

        return None

    def _trim_chat_history(self):
        """Keep history bounded so context growth does not degrade response quality."""
        messages = self.chat_history["messages"]
        if len(messages) <= self.max_history_messages:
            return

        system_message = messages[0]
        recent = messages[-(self.max_history_messages - 1):]
        self.chat_history["messages"] = [system_message] + recent

    def _clean_response_text(self, text: str) -> str:
        """Remove tool-markup artifacts from model text before display/speech."""
        if not isinstance(text, str):
            return ""

        cleaned = re.sub(r"<function=.*?</function>", "", text, flags=re.DOTALL)
        cleaned = " ".join(cleaned.split())
        return cleaned.strip()

    def speak(self, user_input):
        """
        Process user input and generate a response.
        
        1. Updates state to 'Thinking'.
        2. Retrieves relevant context from RAG system.
        3. Routes known tool requests locally.
        4. Invokes the LLM for normal responses.
        5. Updates state to 'Speaking' and plays audio.
        6. Returns text response.
        """
        self.ruby_state = "Thinking"
        
        try:
            tool_reply = self._route_local_tools(user_input)
            if tool_reply:
                response_text = self._clean_response_text(tool_reply)
                self.ruby_state = "Speaking"
                print(f"Ruby: {response_text}")
                self.tts.text_to_speech(response_text)
                self.ruby_state = "idle"
                return response_text

            # Retrieve relevant context from RAG system (used only for this turn).
            rag_context = self.rag.query(user_input, k=3)

            # Add user input to persistent history.
            user_message = HumanMessage(content=user_input)
            self.chat_history["messages"].append(user_message)

            # Build invoke messages with ephemeral RAG context.
            invoke_messages = list(self.chat_history["messages"])
            if rag_context:
                invoke_messages.insert(
                    -1,
                    SystemMessage(content=f"Context from knowledge base:\n{rag_context}")
                )
            
            # Invoke the LLM directly for stable text response generation.
            try:
                ai_msg = self.llm.invoke(invoke_messages)
                self.chat_history["messages"].append(ai_msg)
                response_text = ai_msg.content if hasattr(ai_msg, "content") else None
                if not response_text or not isinstance(response_text, str):
                    response_text = "I didn't quite understand. Could you please rephrase that?"
            
            except Exception as e:
                print(f"Ruby error: {e}")
                response_text = "I am having trouble processing your request right now. Please try again."
            
            response_text = self._clean_response_text(response_text)

            self.ruby_state = "Speaking"
            if response_text and isinstance(response_text, str):
                print(f"Ruby: {response_text}")
            
            # Synthesis speech from the text response
            # Validate response text before synthesis
            if response_text and isinstance(response_text, str) and response_text.strip():
                try:
                    self.tts.text_to_speech(response_text)
                except Exception as tts_error:
                    print(f"TTS error: {tts_error}")
            else:
                print("No valid text provided for synthesis.")
            
            self.ruby_state = "idle"
            self._trim_chat_history()
            return response_text
            
        except Exception as e:
            print(f"Critical error in speak method: {e}")
            self.ruby_state = "idle"
            return "I encountered an error. Please try again."
    
    def listen(self):
        """
        Listen for user audio input.
        
        Updates state to 'Listening' and activates the STT engine.
        """
        self.ruby_state = "Listening"
        transcript = self.stt.listen()
        print(f"User: {transcript}")
        return transcript

    def reset(self):
        """Reset the conversation history to the initial system prompt."""
        self.chat_history = {"messages": [SystemMessage(content=self.system_prompt)]}
        self.ruby_state = "idel"

    def run(self):
        """
        Main loop for console-based interaction.
        Continuously listens and speaks.
        """
        while True:
            try:
                user_input = self.listen()
                if user_input:
                    self.speak(user_input)
            except STTConfigurationError as e:
                self.last_error = str(e)
                self.ruby_state = "Error"
                print(f"Ruby configuration error: {e}")
                break
