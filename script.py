import os
from dotenv import load_dotenv
from google import genai

# This physically loads the variables from the .env file into your environment
load_dotenv()

# Now the client will successfully find the key!
client = genai.Client()

# models
# gemini-2.5-flash
# gemini-2.5-pro
response = client.models.generate_content(
    model="gemini-2.5-flash",
    contents="Explain how AI works in exactly one sentence."
)

print(response.text)