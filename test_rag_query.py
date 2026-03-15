#!/usr/bin/env python3
"""Quick test of RAG query functionality."""

from utiles.ruby_rag import RubyRAG

rag = RubyRAG()

# Test query
test_questions = [
    "What are the campus facilities?",
    "Tell me about admission",
    "What departments are available?",
]

for question in test_questions:
    print(f"\n{'='*60}")
    print(f"Question: {question}")
    print('='*60)
    result = rag.query(question)
    if result:
        print(result[:600])
    else:
        print("No relevant results found")
