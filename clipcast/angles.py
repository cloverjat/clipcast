"""Content angles: steer which moments get picked and how they're captioned.

Each angle has a description (used in the AI prompt) and keywords (used by the free
heuristic scorer when no AI key is set).
"""
from __future__ import annotations

ANGLES: dict[str, dict] = {
    "any": {
        "describe": "the most engaging moments of any kind: strong hooks, surprises, laughs or clear takeaways",
        "keywords": ["crazy", "insane", "no way", "wow", "omg", "bro", "let's go", "secret", "never",
                     "mistake", "money", "best", "worst", "why", "truth", "actually", "wait", "listen"],
    },
    "funny": {
        "describe": "the funniest moments: jokes, banter, reactions, awkward or chaotic moments",
        "keywords": ["haha", "lol", "laugh", "funny", "joke", "bro", "dude", "what", "no way", "stop",
                     "crazy", "why would", "oh my god", "dead", "screaming"],
    },
    "hype": {
        "describe": "high-energy moments: big reactions, wins, shouting, celebrations, wild plays",
        "keywords": ["let's go", "lets go", "insane", "wow", "no way", "oh my god", "omg", "yes", "crazy",
                     "huge", "massive", "w ", "goat", "fire", "unbelievable"],
    },
    "insight": {
        "describe": "useful, educational moments: tips, explanations, lessons, how-tos people would save",
        "keywords": ["how to", "here's how", "the reason", "because", "tip", "learn", "lesson", "mistake",
                     "secret", "step", "strategy", "important", "most people", "you should", "the key"],
    },
    "drama": {
        "describe": "controversial or tense moments: hot takes, disagreements, call-outs, revelations",
        "keywords": ["wrong", "disagree", "never", "worst", "lie", "lied", "truth", "exposed", "beef",
                     "problem", "honestly", "nobody", "scam", "fake", "controversial"],
    },
    "motivational": {
        "describe": "inspiring moments: advice about discipline, success, mindset, never giving up",
        "keywords": ["never give up", "believe", "dream", "work hard", "discipline", "success", "grind",
                     "mindset", "keep going", "you can", "focus", "goal", "future", "consistent"],
    },
    "story": {
        "describe": "self-contained stories: a moment with a setup and a payoff, told from start to finish",
        "keywords": ["one time", "so i", "and then", "remember when", "story", "happened", "suddenly",
                     "turns out", "that's when", "years ago", "i was"],
    },
}


def get_angle(name: str) -> dict:
    return ANGLES.get((name or "any").lower(), ANGLES["any"])
