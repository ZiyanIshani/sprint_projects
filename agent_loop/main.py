import requests
url = "http://localhost:11434/api/chat"
payload = {"model": "llama3.2",
    "messages": [
    {"role":"user","content":"Hello!"}  
    ],
    "stream": False 
    }
response = requests.post(url, json=payload)
print(response)
data = response.json()
print(data['message']["content"])   