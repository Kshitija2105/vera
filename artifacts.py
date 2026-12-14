"""What Vera delivers after a YES, and fallbacks for triggers with no data."""
NOUN = {"dentists": "patients", "salons": "clients", "restaurants": "diners", "gyms": "members", "pharmacies": "customers"}

def _offer(m):
    return next((o["title"] for o in m.get("offers", []) if o.get("status") == "active"), None)

def insight(cat, m):
    """The most useful true fact about this merchant, with what it means."""
    who = NOUN.get(m.get("category_slug"), "customers")
    perf, peer = m.get("performance", {}), cat.get("peer_stats", {})
    ctr, pctr = perf.get("ctr"), peer.get("avg_ctr")
    calls = perf.get("delta_7d", {}).get("calls_pct")
    lapsed = next((v for k, v in m.get("customer_aggregate", {}).items() if k.startswith("lapsed") and isinstance(v, int)), None)
    if ctr and pctr and ctr < pctr:
        return f"your CTR is {ctr*100:.1f}% against a peer {pctr*100:.1f}%, so {who} are seeing you but not acting"
    if calls and calls < 0:
        return f"calls are down {abs(calls)*100:.0f}% this week, so this is a good time to act"
    if lapsed:
        return f"{lapsed} of your {who} have lapsed and can be invited back"
    return f"you had {perf.get('views', 0):,} views and {perf.get('calls', 0)} calls in {perf.get('window_days', 30)} days, a base to build on"

HOOKS = {"perf_dip": ("let's win back enquiries", "a recovery post"),
    "perf_spike": ("let's build on your recent interest", "a follow-up post"),
    "milestone_reached": ("a few fresh reviews would help your listing", "a review request"),
    "review_theme_emerged": ("your reviews deserve a timely reply", "a reply template"),
    "competitor_opened": ("this is a good time to sharpen your listing", "a post on your strengths"),
    "festival_upcoming": ("festive planning is easier when started early", "a festive post"),
    "dormant_with_vera": ("here is one thing worth your time", "a ready-to-use post")}

def fallback(cat, m, t):
    hook, thing = HOOKS.get(t.get("kind"), ("here is one thing worth acting on", "a ready-to-use post"))
    return f"{hook}: {insight(cat, m)}.", thing, "binary_yes_stop"

def artifact(cat, m, t, item=None):
    """Return the finished text for the thing offered. Uses supplied facts only."""
    k, p = t.get("kind"), t.get("payload", {})
    i, offer = m.get("identity", {}), _offer(m)
    name, loc = i.get("name", "us"), i.get("locality", "")
    who = NOUN.get(m.get("category_slug"), "customers")
    deal = f" {offer} is available now." if offer else ""
    post = f"{name}, {loc}.{deal} Message us to book."
    item = item or {}
    about = item.get("summary") or item.get("title", "")
    action = item.get("actionable") or "Check this against your current practice."
    if k == "research_digest" and item:
        return f"Summary: {about}\nSource: {item.get('source', 'category digest')}\nNext step: {action}\n\nPatient message: Hello from {name}. There is new guidance that may matter for your care. Reply to book a check-up."
    if k == "regulation_change" and item:
        return f"Checklist:\n1. Read the change: {about}\n2. {action}\n3. Note who on your team owns it.\n4. File proof that it was done."
    if k == "cde_opportunity" and item:
        return f"Reminder: {item.get('title')}. {action}"
    if k == "supply_alert":
        return f"Customer notice: {name} is checking a supply alert on {p.get('molecule', 'one of our medicines')}. Please bring your strip or message us so we can check the batch."
    if k == "review_theme_emerged":
        theme = str(p.get("theme", "your experience")).replace("_", " ")
        return f"Public reply: Thank you for telling us about {theme}. We are looking into it and would like to make it right. Please message us.\n\nFix list: find when it happens, assign one owner, review again in a week."
    if k == "milestone_reached":
        return f"Hi, thank you for choosing {name}. If you have a minute, we would value an honest Google review."
    if k in ("winback_eligible", "customer_lapsed_hard"):
        return f"Hi, it has been a while. {name}, {loc} would love to see you again.{deal} Reply to book."
    if k == "renewal_due":
        perf = m.get("performance", {})
        return f"Plan summary, last {perf.get('window_days', 30)} days: {perf.get('views', 0):,} views, {perf.get('calls', 0)} calls, {perf.get('directions', 0)} direction requests."
    if k == "gbp_unverified":
        return "Steps: 1. Open your Google Business Profile. 2. Choose Get verified. 3. Pick the method Google offers. 4. Enter the code or finish the video check."
    if k == "category_seasonal":
        trends = ", ".join(str(x).replace("_", " ") for x in p.get("trends", []))
        return f"Shelf checklist ({trends}):\n1. Count stock for rising items.\n2. Reorder those first.\n3. Move them to the front.\n4. Hold reorders on slowing items."
    if k == "active_planning_intent":
        topic = str(p.get("intent_topic", "your plan")).replace("_", " ")
        price = offer or "[your price]"
        return f"Plan: {topic}\nIncluded: [list items]\nPrice reference: {price}\nTiming: [days and hours]\nAnnouncement: New at {name}, {loc}: {topic}. Message us for details."
    if k == "festival_upcoming":
        return f"Celebrate {p.get('festival', 'the festive season')} with {name}, {loc}.{deal} Book your slot early."
    if k == "ipl_match_today":
        return f"Match day at {name}, {loc}: {p.get('match', 'the big game')}.{deal} Message us to order."
    return post
