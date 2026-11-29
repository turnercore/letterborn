"""A stand-in model for tests and for trying things out without a sign-in. Settings: provider.name = "fake"."""

import json

ANSWERS = {
    "soul": json.dumps({
        "name": "Margriet", "work": "mends sails", "lines": ["Threading the biggest needle…"] * 6, "line": "Mends sails and argues with the kettle.", "looks": "A tall woman of sixty with wind-reddened cheeks and a grey plait.",
        "soul": "You are Margriet, sixty-one, and you mend sails in a shed by the canal. " * 4,
    }),
    "day": "I mended a brown sail all morning and the kettle boiled dry.",
    "gossip": json.dumps({"gossip": []}),
    "intro": "Dear friend,\n\nI mend sails by the canal and would like somebody to write to.\n\n"
    "What can you see from your window?\n\nWarmly,\n\nMargriet",
    "transcribe": "Dear Margriet,\n\nMy cat is called Pickle. How is the canal?\n\nYours,\nSam",
    "plan": json.dumps({"lookups": [], "remember": ["cat"]}),
    "reply": "Dear Sam,\n\nThe canal is grey and full. Give Pickle a scratch from me.\n\n"
    "Does Pickle like rain?\n\nWarmly,\n\nMargriet",
    "note": "Dear neighbour,\n\nThe kettle boiled dry again and I thought of you.\n\nWarmly,\n\nMargriet",
    "diary": "The rain came sideways. Sam wrote that the cat is called Pickle, and I laughed out loud in the shed.",
    "notes": json.dumps({"notes": "- ask after Pickle\n\nMy week\n- mended the brown sail", "facts": []}),
    "summary": "I have been mending sails.",
    "test": "HEDGEHOG",
}


def answer(task, prompt):
    if task == "judge":
        choices = prompt.rsplit("Answer with exactly one of: ", 1)[1].split(" | ")
        return "no" if "no" in choices else "none" if "none" in choices else choices[0]
    if task == "soul":  # no two share a name
        return ANSWERS[task].replace("Margriet", next(n for n in ("Margriet", "Fenna", "Sjoerd", "Wiebe") if n not in prompt))
    return ANSWERS[task.removesuffix("-again").removesuffix("-length")]
