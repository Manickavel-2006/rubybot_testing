# Ruby RAG (Retrieval-Augmented Generation) System
from pathlib import Path
from typing import List, Tuple
import warnings
import os
import logging

# Suppress non-critical warnings
os.environ['TF_CPP_MIN_LOG_LEVEL'] = '3'  # Suppress TensorFlow warnings
warnings.filterwarnings('ignore', message='.*embeddings.position_ids.*')
warnings.filterwarnings('ignore', message='.*LangChainDeprecationWarning.*')
warnings.filterwarnings('ignore', category=UserWarning)
warnings.filterwarnings('ignore', category=DeprecationWarning)

import pytesseract
from docx import Document as DocxDocument
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_community.vectorstores import FAISS
from langchain_text_splitters import RecursiveCharacterTextSplitter
from pypdf import PdfReader
from PIL import Image

# Quiet noisy PDF parser logs that do not affect extracted text quality.
logging.getLogger("pypdf").setLevel(logging.ERROR)
logging.getLogger("pypdf._text_extraction").setLevel(logging.ERROR)


class RubyRAG:
    """
    Multi-format RAG system for Ruby assistant.

    Loads .txt/.pdf/.docx/image files from knowledge/, extracts text,
    splits text into chunks, embeds with HuggingFaceEmbeddings,
    and stores vectors in FAISS.
    """

    def __init__(
        self,
        knowledge_path: str = "knowledge",
        embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2",
        chunk_size: int = 500,
        chunk_overlap: int = 50,
    ):
        self.knowledge_path = Path(knowledge_path)
        self.embedding_model = embedding_model
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap
        self.vectorstore = None
        self._ocr_available = True
        self._ocr_warning_logged = False

        self._initialize_vectorstore()

    def _extract_txt(self, file_path: Path) -> str:
        with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
            return f.read()

    def _extract_pdf(self, file_path: Path) -> str:
        reader = PdfReader(str(file_path))
        pages = []
        for page in reader.pages:
            try:
                pages.append(page.extract_text() or "")
            except Exception:
                # Skip malformed page objects without failing document load.
                continue
        return "\n".join(pages).strip()

    def _extract_docx(self, file_path: Path) -> str:
        doc = DocxDocument(str(file_path))
        return "\n".join(p.text for p in doc.paragraphs if p.text).strip()

    def _extract_image(self, file_path: Path) -> str:
        if not self._ocr_available:
            return ""

        image = Image.open(file_path)
        try:
            return pytesseract.image_to_string(image).strip()
        except Exception as e:
            # If OCR is not configured locally, skip image extraction without failing startup.
            if "tesseract is not installed" in str(e).lower() or "tesseractnotfounderror" in type(e).__name__.lower():
                self._ocr_available = False
                if not self._ocr_warning_logged:
                    print("Warning: Tesseract not found. Skipping OCR for image files.")
                    self._ocr_warning_logged = True
                return ""
            raise

    def _load_documents(self) -> List[Tuple[str, str]]:
        """Load supported files from knowledge/ and return [(filename, text), ...]."""
        documents: List[Tuple[str, str]] = []

        if not self.knowledge_path.exists():
            print(f"Warning: Knowledge folder '{self.knowledge_path}' not found")
            return documents

        for file_path in self.knowledge_path.iterdir():
            if not file_path.is_file():
                continue

            suffix = file_path.suffix.lower()
            try:
                text = ""
                if suffix == ".txt":
                    text = self._extract_txt(file_path)
                elif suffix == ".pdf":
                    text = self._extract_pdf(file_path)
                elif suffix == ".docx":
                    text = self._extract_docx(file_path)
                elif suffix in {".png", ".jpg", ".jpeg"}:
                    text = self._extract_image(file_path)
                else:
                    continue

                if text and text.strip():
                    documents.append((file_path.name, text.strip()))
                    print(f"Loaded: {file_path.name}")
            except Exception as e:
                print(f"Error loading {file_path.name}: {e}")

        return documents

    def _initialize_vectorstore(self):
        documents = self._load_documents()
        if not documents:
            print("No documents loaded. RAG system will use default responses.")
            return

        text_splitter = RecursiveCharacterTextSplitter(
            chunk_size=self.chunk_size,
            chunk_overlap=self.chunk_overlap,
            separators=["\n\n", "\n", ". ", " ", ""],
        )

        # Keep per-document source context so name/file queries (e.g., faculty PDFs) are retrievable.
        chunks = []
        for file_name, text in documents:
            source_text = f"Source File: {file_name}\n{text}"
            doc_chunks = text_splitter.split_text(source_text)
            chunks.extend(doc_chunks)

        print(f"Created {len(chunks)} document chunks")

        # Suppress warnings during embedding initialization
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            embeddings = HuggingFaceEmbeddings(model_name=self.embedding_model)
            self.vectorstore = FAISS.from_texts(chunks, embeddings)

    def query(self, question: str, k: int = 3) -> str:
        """Return relevant context for a question."""
        if self.vectorstore is None:
            return ""

        try:
            # Use distance scores so unrelated questions do not inject noisy context.
            scored_docs = self.vectorstore.similarity_search_with_score(question, k=max(k, 6))
            if not scored_docs:
                return ""

            # In FAISS distance-based search, lower score is more similar.
            # Keep only reasonably close matches.
            filtered_docs = [doc for doc, score in scored_docs if score is not None and score < 1.6]
            if not filtered_docs:
                # Fallback: return top few docs so near-miss names/typos still get some useful context.
                filtered_docs = [doc for doc, _ in scored_docs[:k]]
                if not filtered_docs:
                    return ""

            context_parts = ["Relevant Information from Knowledge Base:"]
            for i, doc in enumerate(filtered_docs[:k], 1):
                context_parts.append(f"\n[Source {i}]\n{doc.page_content}")
            return "\n".join(context_parts)
        except Exception as e:
            print(f"Error querying RAG system: {e}")
            return ""

