import requests
from langchain_ollama import ChatOllama
from langchain_core.messages import HumanMessage
from langgraph.graph import StateGraph, MessagesState, START, END

url = "http://localhost:11434/api/chat"
llm = ChatOllama(
    model="llama3.2",
    base_url="http://localhost:11434", 
    temperature=0,
)

messages = [
    (
        "system",
        "You are a helpful assistant that translates English to French. Translate the user sentence.",
    ),
    ("human", "I love programming."),
]
ai_msg = llm.invoke(messages)
print(ai_msg) 