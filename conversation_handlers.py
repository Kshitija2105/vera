"""Multi-turn replies: opt-out, auto-reply, deferral, commitment, off-topic."""
import re
from dataclasses import dataclass, field

@dataclass
class ConversationState:
    merchant: dict = field(default_factory=dict)
    customer: dict | None = None
    trigger: dict = field(default_factory=dict)
    turns: list = field(default_factory=list)   # (role, text)
    flags: dict = field(default_factory=dict)   # shared across one merchant's conversations
    ended: bool = False
    artifact: str = ""
    drafted: bool = False

def has(pattern, text):
    return re.search(pattern, text, re.I) is not None

STOP = r"\b(stop|unsubscribe|not interested|spam|useless|don'?t (message|contact)|band karo|mat bhej\w*|nahi chahiye|pareshan)\b"
AUTO = r"thank you for (contacting|reaching)|will (respond|reply|get back)|automated (assistant|message|reply)|team tak pahuncha|jaankari ke liye|currently (unavailable|closed)|sampark karne ke liye"
LATER = r"\b(later|busy|tomorrow|baad mein|kal|not now|abhi nahi|thodi der)\b"
YES = r"\b(yes|yep|ok(ay)?|sure|go ahead|let'?s do|haan?|chalega|kar ?do|confirm|send it|proceed|theek hai|thik hai|bhej ?do|bhejo|sounds good|please do|join|judrna|judna)\b"
OFF = r"\b(gst|tax|loan|income|legal|visa|electricity|rent|accounts?|accounting|salary|hiring)\b"

def say(state, body, why, cta="open_ended"):
    if any(r == "bot" and t == body for r, t in state.turns):
        return {"action": "wait", "wait_seconds": 3600, "rationale": "Avoid repeating the same message."}
    state.turns.append(("bot", body))
    return {"action": "send", "body": body, "cta": cta, "rationale": why}

def end(state, why):
    state.ended = True
    return {"action": "end", "rationale": why}

def draft(state):
    if state.artifact:
        return state.artifact
    m = state.merchant
    i = m.get("identity", {})
    offer = next((o["title"] for o in m.get("offers", []) if o.get("status") == "active"), None)
    line = f"{offer} at " if offer else "Visit "
    return f"{line}{i.get('name', 'our business')}, {i.get('locality', '')}. Message us to book."

def respond(state: ConversationState, merchant_message: str) -> dict:
    msg = merchant_message.strip()
    seen = [t for r, t in state.turns if r != "bot"]
    state.turns.append(("them", msg))
    if state.ended:
        return end(state, "Conversation already closed.")
    if has(STOP, msg):
        state.flags["opted_out"] = True
        return end(state, "Explicit opt-out; no further outreach.")

    repeated = state.flags.get("last") == msg and len(msg) > 25
    state.flags["last"] = msg
    if has(AUTO, msg) or repeated or seen.count(msg) >= 2:
        n = state.flags["auto"] = state.flags.get("auto", 0) + 1
        if n == 1:
            return say(state, "Looks like an auto-reply. When the owner sees this, just reply YES and I'll take it forward.", "One prompt for the owner.", "binary_yes_stop")
        if n == 2:
            return {"action": "wait", "wait_seconds": 14400, "rationale": "Repeat auto-reply; wait for a person."}
        return end(state, "Auto-reply three times; exiting.")
    state.flags["auto"] = 0

    offers = [o["title"] for o in state.merchant.get("offers", []) if o.get("status") == "active"]
    if offers and has(r"\b(price|cost|charges?|kitna|how much|rate)\b", msg):
        return say(state, f"Current offer: {', '.join(offers)}. Reply YES to go ahead, or STOP.", "Answer from the offer list.", "binary_yes_stop")

    if state.customer:
        if msg in ("1", "2"):
            return say(state, f"Noted, you chose option {msg}. The team will confirm your slot shortly.", "Slot preference captured.", "none")
        if has(YES, msg):
            return say(state, "Thanks, noted. The team will confirm the details shortly.", "Customer confirmed.", "none")
        if has(r"\b(no|nahi)\b", msg):
            return end(state, "Customer declined.")
        return say(state, "Thanks, I'll pass this to the team so they can reply to you.", "Hand off; no invented answer.", "none")

    if has(OFF, msg):
        return say(state, "That one is outside what I can help with; your CA or the relevant expert is the right person. On your listing, reply YES and I'll send the draft here.", "Decline off-topic, return to task.", "binary_yes_stop")
    if has(LATER, msg):
        return {"action": "wait", "wait_seconds": 86400 if has(r"tomorrow|kal", msg) else 3600, "rationale": "Merchant asked for time."}
    if len(msg.split()) <= 5 and has(r"\b(no|nahi|nope)\b", msg) and not has(r"no (problem|issue|worries)", msg):
        return end(state, "Merchant declined; closing politely.")
    def reason():
        first = next((t for r, t in state.turns if r == "bot"), "")
        return first.split(" Want ")[0].split(" Bas reply")[0][:330]
    if has(r"\b(who are you|aap kaun|kaun ho)\b", msg):
        return say(state, "I'm Vera, magicpin's assistant for merchants. I flagged this from your own listing data. Reply YES and I'll send the draft.", "Identify honestly.", "binary_yes_stop")
    if has(r"\b(call me|phone me|call karo|call kar)\b", msg):
        return say(state, "I can't place calls from here, but I can do everything over this chat. Reply YES and I'll send the draft now.", "Stay within what is possible.", "binary_yes_stop")
    if has(r"\b(discount|cheaper|lower the price)\b", msg):
        o = ", ".join(offers) or "none live"
        return say(state, f"I can't change prices from here. Your live offers: {o}. Want the draft built on these? Reply YES.", "Ground in current offers.", "binary_yes_stop")
    if has(r"(not sure|how (will|does|do)|\bwhy\b|trust|expensive|costly|mehnga|wrong|galat|not (down|true)|proof|worth)", msg) and not has(r"\b(yes|haan)\b", msg):
        return say(state, f"Fair question. The basis: {reason()} Reply YES and I'll send the draft, or tell me what looks off.", "Answer the doubt from the data.", "binary_yes_stop")
    if has(r"\b(details|more info|explain|samjhao|tell me more)\b", msg) and state.artifact:
        return say(state, f"Here are the details:\n\n{state.artifact}\n\nReply CONFIRM to proceed, or tell me what to change.", "Provide the artifact.", "binary_confirm_cancel")
    if has(r"already (did|done|have|posted)|pehle se", msg):
        return say(state, "Good, then you're a step ahead. I'll leave this one alone; message me whenever you want the next idea.", "Acknowledge and close the loop.", "none")
    if state.drafted and has(r"\b(change|edit|add|remove|instead|badal\w*)\b", msg):
        return say(state, f"Noted your change: \"{msg[:150]}\". I'll apply it before anything is published. Reply CONFIRM to approve with this change.", "Capture the edit.", "binary_confirm_cancel")
    if has(LATER, msg):
        return {"action": "wait", "wait_seconds": 86400 if has(r"tomorrow|kal", msg) else 3600, "rationale": "Merchant asked for time."}
    if has(YES, msg):
        if state.drafted:
            state.drafted = False
            return say(state, "Confirmed, marked as approved. Next step is publishing; I'll update you here once it is live.", "Approval captured; nothing claimed as published.", "none")
        state.drafted = True
        if has(r"\b(haan|hai|karo|bhej\w*|kar ?do|theek|thik|chalega|mujhe)\b", msg):
            return say(state, f"Badhiya, yeh raha draft:\n\n\"{draft(state)}\"\n\nCONFIRM reply karein, ya changes bhejein.", "Action mode, in the merchant's language.", "binary_confirm_cancel")
        return say(state, f"Great, here is the draft:\n\n\"{draft(state)}\"\n\nReply CONFIRM to proceed, or send me your edits.", "Commitment given: move straight to action.", "binary_confirm_cancel")
    if "?" in msg:
        return say(state, "I don't have a verified answer to that in your details, so I won't guess. Reply YES and I'll send the draft here to review meanwhile.", "Honest about missing data.", "binary_yes_stop")
    state.drafted = True
    return say(state, f"Got it: \"{msg[:120]}\". Here is a draft to start from:\n\n\"{draft(state)}\"\n\nReply CONFIRM, or tell me what to change.", "Turn the merchant's input into an artifact.", "binary_confirm_cancel")
