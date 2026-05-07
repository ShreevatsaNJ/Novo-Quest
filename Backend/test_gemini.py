import os
import google.generativeai as genai
from dotenv import load_dotenv
load_dotenv()
genai.configure(api_key=os.getenv("GEMINI_API_KEY"))

model = genai.GenerativeModel("gemini-2.5-flash") # or whatever is default
prompt = """
        You are a strict Socratic AI teacher acting as a 'Boss' in an educational game.
        The student chose this topic for the duel: "hackathons". Every evaluation and rebuttal must stay grounded in this topic.
        
        The student's latest argument or answer: 'hackathons are good'.

        Evaluate the logical strength, clarity, and factual soundness of what they said with respect to the topic and the conversation history.
        Return ONLY a JSON response matching exactly this format (do not use markdown formatting or code blocks):
        {
            "score": <integer between 1 and 10>,
            "rebuttal": "<a 1-2 sentence Socratic challenge or concession; reference the topic explicitly if one was given>"
        }
"""
response = model.generate_content(prompt)
print("RAW RESPONSE:")
print(repr(response.text))
