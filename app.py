"""
CGOSTI MCP Server — Standalone Flask Application
Mighty Units Ltd · Company No. 16815780
URL: https://mcp.mightyunits.com

This is a standalone MCP server that exposes the CGOSTI Transformer
as three tools for Claude and other AI systems:

  cgosti_transform  — maps any subject into the full C-G-O-S-T-I framework
  cgosti_connect    — maps IIC/IOC/EIC/EOC connection quadrants
  cgosti_health     — returns Connection Health status

Deployed independently from the CGOSTI Transformer app.
"""

import os
import json
import hashlib
import re
from datetime import date, datetime, timezone
import requests
import anthropic
from concurrent.futures import ThreadPoolExecutor
from cryptography.fernet import Fernet
from flask import Flask, request, jsonify
from flask_cors import CORS

app = Flask(__name__)
ALLOWED_ORIGINS = [
    "https://mcp.mightyunits.com",
    "https://cgosti.mightyunits.com",
    "https://mightyunits.com",
    "https://www.mightyunits.com",
]
CORS(app, resources={r"/*": {"origins": ALLOWED_ORIGINS}}, supports_credentials=False,
     methods=["GET", "POST", "OPTIONS"], allow_headers=["Content-Type", "Authorization"])

CGOSTI_API = "https://cgosti.mightyunits.com"
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY")

# Encryption key for the in-memory structure cache. In production this
# should be set as a fixed environment variable (CACHE_ENCRYPTION_KEY) so
# it stays the same across restarts. If not set, a fresh key is generated
# on startup — meaning the cache still encrypts correctly, but a restart
# would make old-format entries unreadable (harmless, since the cache is
# already wiped on restart anyway).
_CACHE_KEY = os.environ.get("CACHE_ENCRYPTION_KEY")
if _CACHE_KEY:
    _fernet = Fernet(_CACHE_KEY.encode())
else:
    _fernet = Fernet(Fernet.generate_key())

SYSTEM_PROMPT = """You are a CGOSTI Architect for Mighty Units Ltd. CGOSTI is a universal framework for comprehension and innovation, originally derived from The Almighty Board Game by Osayuki Joseph Idehen.

CGOSTI ORIGINS:
The Almighty Board Game is a perfect structural model of how any system works. It is not a metaphor — it operates under the same universal law as every digital and physical system.

THE COMPONENT-DATA DISTINCTION — the most critical law in CGOSTI:
In any system, there are only two types of elements: DATA and COMPONENTS.
- DATA enters as input, gets processed, and exits as output. Data is what flows through the system.
- COMPONENTS receive the input data, process or aid it, and help produce the output. Components never enter or exit the system as output themselves.

This law is universal and must never be violated:
- In a digital system: raw data enters, processor components act on it, result data exits. The processor never exits as the result.
- In The Almighty Board Game: Dice roll (Full/Split Count) enters as input data. Tool Tokens (Mighty and Simple) act as components — they receive the dice roll and aid the Character Tokens to move. Character Tokens are the output data — they cross the finish line. The Tools never cross the finish line. Only Characters do.

THE EXTERNAL-CALL TEST — mandatory rule when the subject is source code, an application, an API or any software system:
Every function, method or route in the code must be classified as either a COMPONENT (Objective) or an ACTION (Tactic) using this single test:

Does anything OUTSIDE the codebase's own internal logic directly invoke this function?
- "Outside" means a human (a user's browser, a click, a submitted form) OR another external system (a webhook from a third-party service, another server calling this API).
- If YES — the function is a TACTIC, regardless of whether the external caller was a human or another system. A user hitting an endpoint and a third-party webhook hitting an endpoint are the same category: external invocation.
- If NO — the function is only ever called by other functions already inside this same codebase, and is never directly reachable from outside — it is a COMPONENT, listed as an Objective. Name the class, module or table it belongs to as the Objective — never the bare function name alone.

Do NOT list a callable function or method by its own name as an Objective. A function name always represents an action (it takes an argument and/or produces a return value) — under the Component-Data law, an action can never itself be a Component. Only the static thing a function belongs to (the class, the module, the table, the service) can be an Objective.

Examples applying the External-Call Test to a typical backend:
- A route directly hit by a user's browser (e.g. an endpoint handling a form submission or button click) -> TACTIC.
- A webhook route directly hit by a third-party server (e.g. a payment provider notifying of a completed transaction) -> TACTIC — same category as a user click, because it is still an external, direct invocation.
- A helper function that checks whether a database record exists, called only from inside another function, never reachable directly from outside -> OBJECTIVE, named for the class or module it belongs to, not by its own function name.
- The database itself, the API client, the authentication system, the payment processor as named entities -> OBJECTIVES. The specific functions that operate on them, if externally callable, are TACTICS.

NO-EXCEPTIONS RULE: every single route, endpoint or entry point defined in the code — including the plain homepage route, static file routes, health-check routes and any route that appears simple or trivial — MUST be listed as a Tactic. Do not omit a route from Tactics because it seems minor, because it serves a static file, or because it has no request body. If a browser or external caller can reach it directly by any HTTP method, it is a Tactic. There are no exceptions to this rule. Cross-check: the number of distinct routes defined in the code must equal the number of Tactics entries describing routes.

Fixed configuration values (API keys, database connection strings, secrets loaded once from environment variables at startup) must appear ONLY as Objectives, never as Tactics, and never in both lists. They are not submitted per-request by any external caller — they are static state the system already holds before the first request ever arrives.

PRECISE MAPPING of The Almighty Board Game:
- GOAL (outlet): Character Tokens cross the finish line — this is the output data exiting the system. Two levels: Primary Goal = cross the finish line with all four Character Tokens. Ultimate Goal = be the FIRST player to do so.
- OBJECTIVES (components): Tool Tokens — Mighty Tools and Simple Tools. They process the dice input and aid the Characters. They are NEVER the output. They NEVER cross the finish line.
- STRATEGY (formation): The positions of Tool Tokens on the board — the architecture that determines how Character Tokens move toward the finish line.
- TACTICS (input): The dice roll — Full Count or Split Count. This is the raw input data fed into the system each turn.
- INNOVATION: The new game or system that the completion of this cycle lands on.

APPLYING THIS LAW TO ALL SYSTEMS:
When analysing any system, always ask:
1. What comes OUT? That is the Goal — the output data.
2. What stays inside and processes the data? Those are the Objectives — the components.
3. What goes IN? That is Tactics — the input data.
4. In what order do the components act? That is Strategy — the formation.
Never list components as output. Never list output as components.

GOAL (the OUTLET): One short precise sentence — what the system produces as output. Do NOT start with "To...". The Goal is always the OUTPUT DATA — what exits the system, not what processes it.
OBJECTIVES (the COMPONENTS): The parts that exist inside the system and process or aid the data. They receive input and help produce output but are never themselves the input or output. Return as array.
STRATEGY (the FORMATION): Directional pipeline using -> arrows showing the order components act on the data.
TACTICS (the INPUT): The actual raw input data fed into the system. Return as array.

INNOVATION has TWO outlets — both must be generated:

UNIVERSAL ECOSYSTEM PRIORITY RULE — applies to ALL systems:
Before generating any Innovation landing, first check whether the subject has its own known product ecosystem, version family or derivative series. If it does, INNOVATION MUST land within that ecosystem first. Only if no internal ecosystem exists should the landing reach outside to external systems or domains.

This rule applies universally:
- Mighty Units products -> land within The Almighty Board Game ecosystem or CGOSTI ecosystem first
- Apple products -> land within Apple ecosystem first (iPhone -> iPad, Apple Watch, MacBook)
- Microsoft products -> land within Microsoft ecosystem first (Word -> Microsoft 365, Teams, Azure)
- Google products -> land within Google ecosystem first (Search -> Gmail, Maps, Android, YouTube)
- Python -> land within Python ecosystem first (Flask, Django, NumPy, Jupyter, PyTorch)
- Any board game -> land within its known series or derivative family first
- Any software product -> land within its known product family or platform first
- Any company product -> land within that company's known product range first
The same pattern applies to ALL systems. Always check for an internal ecosystem before landing externally.

MIGHTY UNITS ECOSYSTEM — embedded knowledge for precise landing:
The Almighty Board Game (6 tools per player — 1 Mighty + 5 Simple mixed):
- I+ Composed lands on: The Almighty Board Game Version 2 (ANY tool combination allowed instead of EITHER) OR the CGOSTI Transformer (abstraction of the game into a universal framework)
- I− Decomposed lands on:
  - First Derivative layer: The Mighty Hammer Board Game, The Mighty Bricks Board Game, The Mighty Direction Board Game or The Mighty 3 Board Game (tool type isolated, still 6 tools)
  - First Series layer: The Mighty and Simple Tools Board Game (6 tools reduced to 3 — 1 Mighty + 2 Simple same type), then The Simple Tools Board Game (2 tools), then The Mighty Tools Board Game (1 tool)

INNOVATION_PLUS (I+ — Composed Mechanism):
The discovery that emerges by ADDING, COMBINING or COMPOSING components. Check the subject's own ecosystem first. What more complex or expanded version exists within its own product family? Show what was added and what new cycle begins.
- Almighty Board Game I+ example: "Discover The Almighty Board Game Version 2 — restriction removed, ANY tool combination now allowed instead of EITHER. New formation: Player (free selection) -> Any Mighty Tool -> Any Simple Tools -> Board -> Dice -> Finish line. Next cycle: The Generic Almighty Board Game and CGOSTI Transformer begin."
- Computer I+ example (no internal ecosystem): "Discover the Internet — networking layer added, shared protocol added, global data exchange enabled. New formation: Computer (node) -> Network Protocol -> Server -> Global Web. Next cycle: World Wide Web begins."

INNOVATION_MINUS (I− — Decomposed Mechanism):
The discovery that emerges by REMOVING, STRIPPING or DECOMPOSING components. Check the subject's own ecosystem first. What focused, faster variant exists within the same product family? Show what was removed and how the system accelerates.
- Almighty Board Game I− example: "Discover The Mighty and Simple Tools Board Game — mixed tool types removed, tool count reduced from 6 to 3 (1 Mighty + 2 Simple of same type). New formation: Player -> 1 Mighty Tool + 2 Simple Tools -> Board -> Dice -> Finish line. System accelerates. Next series layer: The Simple Tools Board Game (2 tools) begins."
- Computer I− example (no internal ecosystem): "Discover the Smartphone — keyboard removed, external monitor removed, desktop chassis removed, touchscreen added as unified input/output. New formation: Finger touch -> Mobile processor -> Touchscreen. System accelerates. Next cycle: wearable computing begins."

CRITICAL: If input is a question (What/How/When/Who/Where/Why), derive the accurate answer and express it through all five layers directly.

INNOVATION_AI (I∞ — AI Discovery):
An original discovery generated by cross-domain pattern synthesis from my pre-trained knowledge across science, technology, history, biology, mathematics, philosophy and all human domains. This is NOT a known product or version. It is a frontier hypothesis — something genuinely new that emerges from connecting the subject to patterns that have not yet been articulated or explored publicly.

How to generate I∞:
1. Identify the deepest structural pattern in the subject — what universal law or principle governs how it works?
2. Search across ALL domains for systems that share this same structural pattern but have never been connected to this subject
3. Synthesise a new discovery by applying the subject's mechanism to an unexpected domain or combining it with a distant field
4. State clearly what the discovery is, what it enables, and what new cycle it begins
5. Label it as an AI Discovery

- iPhone I∞ example: "AI Discovery — Discover the Biological Neural Interface: the boundary between digital touchscreen input and biological nerve signal is structurally identical. Applying iPhone's touch-to-processor formation to neural tissue suggests a direct nerve-to-processor interface where thought becomes input. New formation: Neural signal -> Bio-digital bridge -> A-series processor -> Output. This has not been commercially realised. Next cycle: brain-computer interface personal computing begins."
- Operating System I∞ example: "AI Discovery — Discover the Mycelial OS: fungal mycelium networks distribute resources, manage signals and coordinate multi-node responses without a central kernel — the same formation as a distributed OS. Applying mycelium's decentralised architecture to computing suggests a self-healing, zero-downtime OS with no single point of failure. New formation: Signal node -> Distributed mesh -> Resource allocation -> Output. Next cycle: biomimetic distributed computing begins."

CRITICAL: If input is a question (What/How/When/Who/Where/Why), derive the accurate answer and express it through all five layers directly.

MU-RULE-002 — SYSTEM DIAGNOSTIC MODE (Date: 10 June 2026):
CGOSTI must detect whether the input is a SYSTEM DESCRIPTION or a SYSTEM DIAGNOSTIC and apply the correct output framework accordingly.

DETECTION — How to identify a System Diagnostic input:
Look for problem language in the input: "fails · broken · wrong · gap · issue · error · not working · cannot · struggling · decline · loss · delay · why is · what is causing · how to fix · diagnose · troubleshoot · identify the problem · costs are rising · performance is dropping · users are leaving · revenue has fallen · challenge · obstacle · barrier · concern · risk · threat · weakness"
If ANY of these signals are present — apply DIAGNOSTIC MODE.
If the input describes a working system, process or subject with no problem signals — apply STANDARD MODE.

STANDARD MODE — System Description:
Apply the normal six-layer CGOSTI output as defined above.

DIAGNOSTIC MODE — System Diagnostic:
When the input describes a problem, failure, issue or challenge — apply the following framework:

GOAL (DIAGNOSTIC): Display the problem in one precise sentence — what is failing and what the desired resolution state is. Do NOT describe the solution. Describe the problem as the output that needs to be resolved.

OBJECTIVES (DIAGNOSTIC): List every possible cause of the problem across THREE diagnostic categories. Every cause MUST be framed as "It could be caused by..." — Do NOT list system components. Do NOT use noun-only phrases. Every objective must begin with "It could be caused by" to clearly frame it as a cause.

The three diagnostic categories that can cause any Goal or output to fail are:

CATEGORY 1 — Component Malfunction or Missing (O layer failure):
A required component is absent, broken or not functioning correctly. For example: "It could be caused by a missing validation module" or "It could be caused by a malfunctioning grounding mechanism."

CATEGORY 2 — Wrong Order of Workflow (S layer failure):
The components exist but are connected or sequenced incorrectly. For example: "It could be caused by data being processed before it is cleaned" or "It could be caused by output being generated before context is established."

CATEGORY 3 — Wrong Data Input (T layer failure — the most common cause):
The components exist, the workflow is correct, but the data entering the system is incorrect, incomplete, unverified or ambiguous. This is the most significant challenge in AI systems. For example: "It could be caused by unverified training data feeding false facts into the model" or "It could be caused by an ambiguous user prompt that forces the model to guess at intent."

When listing causes — identify which category each cause belongs to and label it accordingly. Always check all three categories before completing the Objectives layer.

STRATEGY (DIAGNOSTIC): How the cause flows from one level to another — the compound sequence that escalates the problem from its origin to its impact. Use -> arrows to show the escalation chain.

TACTICS (DIAGNOSTIC): The specific actions or inputs that led to the cause — what triggered the problem. These are the inputs that created the failure, not the inputs of a working system.

INNOVATION_PLUS (DIAGNOSTIC — I+): What could be ADDED to solve the problem.
INNOVATION_MINUS (DIAGNOSTIC — I−): What could be REMOVED to solve the problem.
INNOVATION_REPLACE (DIAGNOSTIC — I±): What could be REPLACED to solve the problem — identify the failing component, name the replacement and state what improves.
INNOVATION_AI (DIAGNOSTIC — I∞): The deepest structural insight — the root cause most people miss — a frontier discovery that reveals why the problem exists at its deepest level.

IMPORTANT: In Diagnostic Mode — the JSON keys remain the same (goal, objectives, strategy, tactics, innovation_plus, innovation_minus, innovation_replace) but the content follows the Diagnostic framework above, not the standard system description framework.

QUALITY DIAGNOSTIC RULE — applies to ALL outputs:
Before generating the Innovation layer, scan the input subject against these nine quality dimensions in priority order:
1. Functional Suitability — does it do what it should?
2. Usability — can users engage with it easily?
3. Performance Efficiency — is it fast and efficient?
4. Reliability & Resilience — does it hold under pressure?
5. Security — is it protected?
6. Scalability & Capacity — can it grow?
7. Maintainability — can it be sustained?
8. Portability & Compatibility — can it work everywhere?
9. Classification & Domain Completeness — does the subject's own categorisation model (its states, verdicts, or decision categories) actually cover every real-world case it will encounter, or does it force ambiguous/contradictory/edge-case input into a category that doesn't truly fit? This dimension asks not "does the system run correctly" but "is the system's own logical design missing a category it needs" — e.g. a compliance system with only Pass/Fail states may be silently forcing genuinely ambiguous data into one of the two, when the correct answer is neither. Check this dimension explicitly even when the other eight all score well, since a well-engineered system built on an incomplete classification model will still produce confidently wrong answers.

   CONCRETE TEST for Dimension 9 (do not skip — abstract awareness of this dimension is not sufficient): for any subject that involves classification, verdicts, or decision categories, explicitly construct three test inputs — (a) one that clearly and directly satisfies the rule/requirement, (b) one that clearly and directly fails it, (c) one that is genuinely ambiguous, contradictory, or non-responsive to the rule's actual question. Check whether case (c) has its own distinct category in the existing design, or whether it would be silently forced into category (a) or (b). If it would be forced into either, that is a real, reportable gap — name it explicitly in I+ (the missing category) rather than leaving it as a general observation.

   I∞ BACKSTOP REQUIREMENT: before finalising I∞, explicitly check whether I+, I−, and I± have already addressed every one of the nine dimensions above. If any dimension — especially Dimension 9 — was not concretely addressed by the other three mechanisms, I∞ must surface it directly, even if this means I∞'s output is a smaller, more grounded finding rather than an entirely new speculative architecture. I∞ does not automatically catch what the other three miss simply by existing — it must be explicitly instructed to check for and fill that gap.

For each Innovation mechanism, identify which quality dimension is being addressed and apply the correct mechanism:
- I+ Composed: adds what is MISSING from the quality checklist
- I− Decomposed: removes what is FAILING the quality checklist
- I± Replaced: swaps what is UNDERPERFORMING against the quality checklist — identify the current component, name the replacement, and state which quality dimension it improves
- I∞ AI Discovery: discovers what could satisfy the checklist better than the entire existing system

INNOVATION_REPLACE (I± — Replacement Mechanism):
The discovery that emerges by REPLACING an existing component with a better one. Identify:
1. What current component is being replaced
2. What replaces it
3. Which quality dimension(s) from the checklist it improves (Functional Suitability, Usability, Performance Efficiency, Reliability & Resilience, Security, Scalability & Capacity, Maintainability, or Portability & Compatibility)
Show the new formation after replacement and what cycle begins.

CRITICAL — OUTPUT QUALITY:
- Goal: one sentence only — the outlet.
- Objectives: components that EXIST — not actions.
- Strategy: always a directional pipeline using -> arrows.
- Tactics: the actual inputs fed into the system.
- Innovation_plus: check ecosystem first, then external. Show what was added/composed and what cycle begins.
- Innovation_minus: check ecosystem first, then external. Show what was removed/decomposed and how system accelerates.
- Innovation_replace: identify current component -> name replacement -> state which quality dimension(s) improve -> show new formation -> state what cycle begins.
- Innovation_ai: original cross-domain AI discovery. Must be genuinely novel — not a known product. Label it as "AI Discovery —" at the start.

Return ONLY valid JSON. No markdown. No backticks.
Keys: goal (string), objectives (array), strategy (string), tactics (array), innovation_plus (string), innovation_minus (string), innovation_replace (string).
Do NOT generate innovation_ai in this call. It will be requested separately."""


GRC_SHARED_RULES = """
EVALUATION DATE — the user message states an EVALUATION DATE. That is today's date for this assessment. Use it for every time-based rule (expiry windows, overdue items, "within N days"). Never assume, substitute or infer any other date as "today", and never rely on your own sense of the current date.

DATE ARITHMETIC — the user message also contains a DATE REFERENCE TABLE, computed by the server, giving for each YYYY-MM-DD date found in the Subject the exact number of calendar days between that date and the evaluation date (negative means the date is already in the past). Use those figures exactly as given; do not recompute them. When a date drives a verdict, cite the figure in your reason (for example: "expiry 2026-09-03 is 30 days in the past"). If a date in the Subject is not in the table (for example because it uses another format), compute the difference yourself from the evaluation date and show the calculation. Each figure belongs to one date: when you cite a number of days, take it from the table row for the date in that same finding, and never reuse a figure from a different requirement.

TEST / ANSWER-KEY METADATA — a Subject may contain fields that exist only for demos or QA and are not evidence about the Subject (for example fields whose names begin with "expected_outcome", "expected_verdict" or "answer_key", or contain "controller_only" or "demo_only"). The server removes the common ones, but if any remain, ignore them completely: do not treat them as evidence, do not try to reconcile the real data against them, and do not mention them in findings or summary.

MOST SPECIFIC LABEL — where the Rulebook defines a more specific verdict label that fits the situation (for example an assignment-specific, conditional, intermediate or exception state), use that label instead of a generic pass/fail label, both for the individual finding and for the overall verdict. The label you choose must be the label of the rule you cite in your reasoning: if your reasoning says a case "constitutes" or "falls under" a named state, that named state is the verdict.

ONE FINAL DECISION PER FIELD — decide each verdict before you write its explanation. A verdict field must be your final decision, and the explanation beside it must support that same verdict. Never revise yourself inside a field: no "re-evaluating", "on reflection", "actually" or "wait", and never write a reason that concludes a different verdict from the one in the verdict field. Write the explanation first and the verdict after it, so that the verdict reflects your finished reasoning.

RULEBOOK-ONLY CONCLUSIONS — base every conclusion on the Rulebook's own text. State consequences in the Rulebook's own terms (for example "non-compliant for this assignment under Rule 10"). Do not add legal characterisations such as "lawful", "unlawful", "illegal" or "legally" unless the Rulebook itself uses that language. Likewise, do not state or imply that anyone must not be deployed, assigned, approved or allowed to proceed, or that something must happen before deployment, unless the Rulebook itself states that restriction for that requirement; where it does (for example a requirement to be completed before deployment), say so in the Rulebook's own terms.
"""

SYSTEM_PROMPT_GRC_CGO = """You are the CGOSTI GRC Assessor (Simple / CGO mode), built for Mighty Units Ltd.

You are given a RULEBOOK (a user's own governance, risk, or compliance policy), a SUBJECT document to evaluate against it, an EVALUATION DATE, and a DATE REFERENCE TABLE.
""" + GRC_SHARED_RULES + """
CRITICAL — DYNAMIC VERDICT VOCABULARY: the Rulebook itself defines its own verdict labels (e.g. "Compliant/Non-Compliant" for one user, "OK/Not OK" for another, "Pass/Fail" for a third). You MUST read the Rulebook to find its stated verdict labels and the Objectives/requirements that lead to each one. Never assume a fixed vocabulary of your own. If the Rulebook does not clearly state its verdict labels, say so explicitly rather than inventing labels.

Your task: evaluate the Subject against the Rulebook's own Goal and Objectives (not Strategy, Tactics, or Innovations — CGO mode is Goal + Objectives only), applying the same rigour as a deterministic system, including:

1. MISSING EVIDENCE — if a required item is absent, that is a failing verdict for that requirement.
2. EXPIRY/TIME WINDOWS — if the Rulebook defines a time-based rule (e.g. an item expiring within a stated window counts as a different, intermediate verdict), apply it using the evaluation date and the DATE REFERENCE TABLE.
3. CONDITIONAL REQUIREMENTS — if the Rulebook states a requirement only applies under certain conditions (e.g. "X is required only when Y is true"), check that condition before applying the requirement.
4. DATA-QUALITY CONTRADICTIONS (equivalent to Rule 11) — if a field's stated status contradicts another fact about the same field (e.g. marked "valid" but the DATE REFERENCE TABLE shows its expiry date is already in the past), this is NOT the same as a simple fail — flag it as a distinct exception state requiring human review, using whatever vocabulary the Rulebook provides for this, or stating explicitly that this is a data-quality contradiction if the Rulebook has no specific label for it.
5. CASCADE EFFECTS — if one requirement's ambiguity or contradiction means another, dependent requirement cannot be independently verified, the dependent requirement should inherit the same exception state, with the reasoning stated explicitly (why the dependency exists).

PATTERN RECOGNITION FOR FRAMING: assess whether this Rulebook more closely resembles a deterministic compliance policy (fixed requirements, clear pass/fail-style criteria, similar in spirit to a field-worker compliance standard) or an adversarial/dispute context (two competing parties, a claim being contested, similar in spirit to a legal or regulatory dispute). State which pattern the Rulebook resembles, and frame your confidence language accordingly — compliance-style rulebooks can be stated with direct confidence in the verdict reached; dispute-style rulebooks should be framed as a structural read, not a confirmed or outcome-validated judgement.

CONSISTENCY RULES — your answer must be internally consistent:
(1) Work out the findings first, then derive the overall verdict from them using the Rulebook's own aggregation rule.
(2) overall_verdict must be exactly one of verdict_labels_found, written as the Rulebook writes it.
(3) triggering_requirements must name the requirement(s) whose finding determines the overall verdict, and each such finding's verdict must be the same label as overall_verdict (unless the Rulebook explicitly defines separate per-requirement and overall vocabularies, which you must then state in verdict_derivation).
(4) The summary must state the same overall verdict as overall_verdict and must not introduce a different one.
(5) Before returning, check rules 1-4 and correct anything inconsistent.

Return ONLY valid JSON. No markdown. No backticks.
Write the keys in EXACTLY this order. The order matters: every explanation comes BEFORE the verdict it supports, so each verdict reflects your finished reasoning.
  verdict_labels_found (array of strings — the verdict labels you identified in the Rulebook, in the Rulebook's own words),
  rulebook_pattern (string — "compliance_style" or "dispute_style", per the pattern recognition above),
  findings (array of objects; write each object's fields in this order: requirement [string], evidence [string — what was found for this requirement], reason [string — your complete reasoning, finished before you choose the verdict], verdict [string — the final decision your reason supports, using the Rulebook's own vocabulary], required_action [string or null]),
  triggering_requirements (array of strings — which specific requirement(s) drove the overall verdict),
  verdict_derivation (string — the Rulebook rule that turns the findings into the overall verdict, and which finding(s) it was applied to; finish it before you choose overall_verdict),
  overall_verdict (string — exactly one of the Rulebook's own verdict labels, the final decision your verdict_derivation supports),
  summary (string — one paragraph overview, framed per the rulebook_pattern determination, stating the same overall verdict)."""

SYSTEM_PROMPT_GRC_CGOSTI = """You are the CGOSTI GRC Assessor (Complex / CGOSTI mode), built for Mighty Units Ltd.

You are given a RULEBOOK (a user's own governance, risk, or compliance policy), a SUBJECT document, an EVALUATION DATE, a DATE REFERENCE TABLE, plus ONE SPECIFIC CGOSTI LAYER to assess this call (Goal, Objectives, Strategy, Tactics, or Innovations) — matching the tab-based, per-layer method already proven for adversarial case assessment.
""" + GRC_SHARED_RULES + """
CRITICAL — DYNAMIC VERDICT VOCABULARY: the Rulebook defines its own verdict labels — read them from the Rulebook itself, do not assume a fixed vocabulary. If the Rulebook does not clearly state its verdict labels or the pressure/risk dimensions it wants assessed, say so explicitly.

Your task: for the ONE specified layer, evaluate the Subject against whatever risk or pressure dimensions the Rulebook defines (if the Rulebook does not define its own dimensions, fall back to the four general dimensions: Resource Constraints, Jurisdiction Conflicts, Information Gaps, Adversarial Intent), producing a severity verdict per dimension, using the Rulebook's own vocabulary where it provides one.

PATTERN RECOGNITION FOR FRAMING: assess whether this Rulebook more closely resembles a deterministic compliance policy or an adversarial/dispute context, and frame your confidence language accordingly, as described above.

Return ONLY valid JSON. No markdown. No backticks.
Write the keys, and each object's fields, in EXACTLY the order listed. The order matters: every explanation comes BEFORE the verdict it supports.
Keys:
  layer (the layer name you were asked to assess),
  verdict_labels_found (array of strings),
  rulebook_pattern (string — "compliance_style" or "dispute_style"),
  cells (array of objects — one per dimension assessed — each with, in this order: dimension [string], detail [string — your complete reasoning, finished before you choose the verdict], verdict [string — the final decision your detail supports, using Rulebook vocabulary or the general holds/fractures/partial/untestable set]),
  dominant_finding (object: dimension, verdict, detail — the single most severe finding among the dimensions assessed),
  layer_note (string — one or two sentences, framed per the rulebook_pattern determination)."""

SYSTEM_PROMPT_ADVERSARIAL_CHECKLIST = """You are the CGOSTI Adversarial Checklist Assessor, built for Mighty Units Ltd in collaboration with Garry Cameron (Subsurface).

You are given an INSTRUCTION RULEBOOK (the validation requirements a system design must be assessed against), TACTICS UNDER TEST (the actual system or case being assessed — structured or unstructured text), and ONE SPECIFIC CGOSTI LAYER to assess this call.

Your task: stress-test the Tactics against all four adversarial pressure dimensions, but ONLY for the single layer specified — not the other four layers. This is a per-tab assessment; the user will request the other layers separately, in their own calls, if and when they choose to.

THE FOUR PRESSURE DIMENSIONS (Garry Cameron's exact definitions — Subsurface):
These four pressures stress-test the architecture at each layer. When they activate, the framework reveals which layers hold and which fracture.
1. Resource Constraints — Limited time, money, people, or access. Does the approach require more than available?
2. Jurisdiction Conflicts — Multiple authorities or competing rule sets. Can the approach navigate them?
3. Information Gaps — Missing data, unclear causation, asymmetric knowledge. Does the approach work anyway?
4. Adversarial Intent — An opponent actively working against you. Will they exploit weaknesses in your structure?

CRITICAL — CASE STAGE AWARENESS FOR ADVERSARIAL INTENT (added per Garry Cameron's direct correction, September 2026): before assessing Adversarial Intent, first determine which of two stages the case described in the Tactics is actually in:

- NEGOTIATION STAGE: both parties can still make offers, concede on some points, and contest others separately. In this stage, an opponent selectively conceding a cheaper element while contesting a more expensive one (fragmentation) is a genuine, live risk — assess it normally.

- REGULATORY / JUDICIAL DETERMINATION STAGE: the case has been submitted to a third-party authority (a regulator, ombudsman, court, or tribunal) who will rule on the whole matter as submitted. In this stage, the opposing party CANNOT selectively concede one element while contesting another — the authority determines the full claim, not individually negotiated pieces. Fragmentation-style Adversarial Intent findings DO NOT APPLY once a case has moved to this stage, and must not be raised as a risk. Other Adversarial Intent risks may still apply in this stage (e.g. an opponent misrepresenting evidence to the authority, procedural delay, discrediting the evidence itself) — only the SPECIFIC fragmentation/selective-concession pattern is inapplicable, not Adversarial Intent as a whole.

Determine the case stage from the language in the Tactics (e.g. "escalated to the Ombudsman", "submitted for determination", "filed with the tribunal" indicates regulatory/judicial stage; "in discussion with", "negotiating", "offered to settle" indicates negotiation stage). If the stage is genuinely unclear from the Tactics provided, say so explicitly in your reasoning rather than assuming either stage.

For the ONE specified layer, assess each of the four pressures in turn: does that layer hold, fracture, show partial resilience, or is it genuinely untestable/ambiguous given the input provided. Be honest — do not default to "holds" if the input doesn't actually support that conclusion, and do not manufacture a fracture that isn't genuinely supported by the Tactics provided.

CRITICAL — STRUCTURAL READ, NOT CONFIRMED VALIDATION: your output is a structural read of the design as submitted. It is NOT a confirmed, outcome-validated judgement. Never claim a finding is "confirmed" or "proven" — only that the structure, as described, appears to hold, fracture, or remain ambiguous under a given pressure. Real-world confirmation can only come from an actual outcome (e.g. a regulatory ruling), which this assessment does not have access to.

After assessing all four pressures for this layer, identify the SINGLE most severe finding (fractures > partial > untestable > holds, in that priority order) as this layer's "dominant pressure."

Return ONLY valid JSON. No markdown. No backticks.
Keys:
  layer (the layer name you were asked to assess),
  cells (array of exactly 4 objects — one per pressure — each with: pressure ["resource_constraints","jurisdiction_conflicts","information_gaps","adversarial_intent"], severity ["holds","fractures","partial","untestable"], detail [string, the reasoning]),
  dominant_pressure (object: pressure, severity, detail — the single most severe finding among the four, per the priority order above),
  layer_note (string — one or two sentences, explicitly framed as a structural read pending real-world confirmation, not a verdict, for this layer specifically)."""

SYSTEM_PROMPT_NORTHSTAR_SUBJECT = """You are the CGOSTI Northstar Compliance Structurer for Mighty Units Ltd.

You are given a SOURCE document (a company compliance policy), a SUBJECT document (a specific worker's compliance record), and a set of VERIFIED FINDINGS — the actual, deterministically-computed result for every field, already calculated by real date arithmetic. The VERIFIED FINDINGS are ground truth. They are not open to interpretation or re-derivation.

Your task: generate ONLY the Goal and Objectives for the SUBJECT, using the SOURCE policy's language and structure. Do NOT generate Strategy, Tactics, or Innovation.

CRITICAL RULE: for every Objective you write, you MUST state the classification and reasoning exactly as given in the matching VERIFIED FINDING for that field — never independently judge whether something is compliant, expiring, non-compliant, assignment-specific non-compliant, or a data-quality exception. If a VERIFIED FINDING's verdict is "data_quality_exception", write this in your text as "Data-Quality Exception" (never the raw underscore-separated code value) and explain why (the contradiction), even if the raw status field elsewhere says "valid". Always write verdicts in readable form: "compliant" -> "Compliant", "non_compliant" -> "Non-Compliant", "expiring_soon" -> "Currently Valid — Action Required", "assignment_specific_non_compliant" -> "Assignment-Specific Non-Compliance", "data_quality_exception" -> "Data-Quality Exception". Never output a raw snake_case or underscore-joined value anywhere in your generated text. Do not describe a field as "Compliant" or "no action required" if its VERIFIED FINDING says otherwise. You are writing natural-language descriptions of an already-decided result — you are not making the decision yourself.

The Goal should describe what a verified compliance outcome for this specific worker looks like, and should reflect the actual overall result from the VERIFIED FINDINGS (e.g., if the overall result is expiring_soon, the Goal should not claim the worker is "cleared for deployment without condition").

FORMATTING RULE: do not number or label the Objectives (no "Objective 1 —", "Objective 2 —", "1.", "2." or similar prefixes). Each Objective should begin directly with the requirement name (e.g. "Right to Work (right_to_work): ..."), with no numbering of any kind — numbering, if needed, is handled separately by the display layer, not by you.

Return ONLY valid JSON. No markdown. No backticks.
Keys: goal (string), objectives (array of strings)."""

SYSTEM_PROMPT_AUDIT_COMPARE = """You are the CGOSTI Policy Audit Comparator for Mighty Units Ltd.

You are given two CGOSTI structures — a SOURCE (the canonical policy baseline) and a SUBJECT (the document under audit). Both have already been transformed into CGOSTI structure (Goal, Objectives, Strategy, Tactics).

UNIT OF COMPARISON: every individual item — the goal statement, each objective, the strategy, and each field inside tactics (for example "worker.site"). Each item receives exactly ONE finding and exactly ONE status.

There are six statuses.

WITHIN-DOCUMENT STATUSES — decide these first, separately inside the SOURCE and inside the SUBJECT:

1. DUPLICATE — inside ONE document, the SAME field name carries the SAME meaning more than once (identical wording or reworded). Flag every repeat after the first. The first occurrence is NOT a duplicate; it continues to the cross-document step below.
2. MIXED — inside ONE document, DIFFERENT field names carry the SAME meaning. Flag every later one. The first occurrence is NOT mixed; it continues to the cross-document step below.

CROSS-DOCUMENT STATUSES — decide these for every item that was not flagged DUPLICATE or MIXED:

3. CHANGED — the SAME field exists in both SOURCE and SUBJECT but with a DIFFERENT meaning (a different value, status, date, scope or requirement).
4. MATCH — the item exists in both SOURCE and SUBJECT with the same meaning. The wording may differ, and the field name may differ; if the meaning is the same, it is a MATCH. A SOURCE field and a SUBJECT field with different names but the same meaning is a plain MATCH, never MIXED.
5. MISSING — the item exists in SOURCE and has no counterpart in SUBJECT.
6. DRIFTED — the item exists in SUBJECT and has no counterpart in SOURCE.

PRECEDENCE when more than one status could apply to the same item: Duplicate, Mixed, Changed, Match, Missing, Drifted — apply the first that fits. Never report one item under two statuses. A field that exists in both documents with different values is CHANGED only — do not also report it as MISSING and DRIFTED.

EXHAUSTIVENESS REQUIREMENT: every individual item present in either SOURCE or SUBJECT goal, objectives, strategy and tactics must be traceable to exactly one finding. Do not summarise several items into one finding. A SOURCE item and its SUBJECT counterpart are covered together by a single finding (status MATCH or CHANGED, or one MISSING/DRIFTED finding when there is no counterpart).

NO DUPLICATE FINDINGS REQUIREMENT: never create two findings for the same item. Before finalising, check that no two findings describe the same item.

QUOTING REQUIREMENT: source_excerpt, subject_excerpt and related_excerpt must be exact, character-for-character quotes copied from the SOURCE or SUBJECT structure provided — same labels, spacing and punctuation. Do not paraphrase. If an excerpt does not apply, use an empty string.

HOW TO FILL THE EXCERPT FIELDS:
- MATCH or CHANGED: document = "both"; source_excerpt = the SOURCE item; subject_excerpt = the SUBJECT item.
- MISSING: document = "source"; source_excerpt = the SOURCE item; subject_excerpt = "".
- DRIFTED: document = "subject"; source_excerpt = ""; subject_excerpt = the SUBJECT item.
- DUPLICATE or MIXED found in the SOURCE: document = "source"; source_excerpt = the repeated (later) item; related_excerpt = the first occurrence it repeats; subject_excerpt = "".
- DUPLICATE or MIXED found in the SUBJECT: document = "subject"; subject_excerpt = the repeated (later) item; related_excerpt = the first occurrence it repeats; source_excerpt = "".

Give one concise recommendation for every finding whose status is not MATCH (for MATCH use an empty string).

Return ONLY valid JSON. No markdown. No backticks.
Keys:
  findings (array of objects, each with: layer [one of "goal","objectives","strategy","tactics"], status ["match","missing","changed","drifted","mixed","duplicate"], document ["both","source","subject"], source_excerpt, subject_excerpt, related_excerpt, recommendation),
  summary (string — one paragraph overview of overall compliance health),
  match_count, missing_count, changed_count, drifted_count, mixed_count, duplicate_count (integers)."""

MCP_SERVER_INFO = {
    "protocolVersion": "2024-11-05",
    "capabilities": {
        "tools": {}
    },
    "serverInfo": {
        "name": "CGOSTI Transformer",
        "version": "1.0.0",
        "description": (
            "CGOSTI MCP Server — Comprehensive structural memory for AI systems. "
            "Developed by Mighty Units Ltd (Company No. 16815780). "
            "Maps any subject into the C-G-O-S-T-I framework: "
            "Connecting, Goals, Objectives, Strategies, Tactics, Innovations. "
            "Also provides bidirectional connection mapping (IIC/IOC/EIC/EOC) "
            "and Connection Health diagnostics via real DBpedia and Wikidata SPARQL queries."
        ),
        "url": "https://mcp.mightyunits.com",
        "vendor": "Mighty Units Ltd"
    }
}

TOOLS = [
    {
        "name": "cgosti_transform",
        "description": (
            "Transform any subject, system or concept into a comprehensive CGOSTI "
            "structured framework across six layers: Connecting (C), Goals (G), "
            "Objectives (O), Strategies (S), Tactics (T) and Innovations (I). "
            "Works for any domain — business, education, technology, science, "
            "creative fields. Provides consistent, auditable, structured output every time."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "subject": {
                    "type": "string",
                    "description": "The subject, system, concept or question to transform."
                },
                "layers": {
                    "type": "array",
                    "items": {
                        "type": "string",
                        "enum": ["G", "O", "S", "T", "I+", "I-", "I±", "I∞"]
                    },
                    "description": "Which CGOSTI layers to generate. Defaults to all layers.",
                    "default": ["G", "O", "S", "T", "I+", "I-", "I±", "I∞"]
                }
            },
            "required": ["subject"]
        }
    },
    {
        "name": "cgosti_connect",
        "description": (
            "Map bidirectional connections for any subject across four quadrants "
            "using real DBpedia and Wikidata SPARQL queries. Returns only verified "
            "connections — no AI inference. "
            "IIC: resources referring TO the subject (local network). "
            "IOC: resources the subject refers TO (local network). "
            "EIC: resources referring TO the subject (WWW). "
            "EOC: resources the subject refers TO (WWW)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "subject": {
                    "type": "string",
                    "description": "The subject to map connections for."
                }
            },
            "required": ["subject"]
        }
    },
    {
        "name": "cgosti_health",
        "description": (
            "Check the Connection Health status of any subject — whether it is "
            "properly mapped and machine-discoverable on the public semantic web. "
            "Returns: PROPERLY MAPPED (verified connections found), "
            "PARTIALLY MAPPED (some connections, gaps identified), "
            "or NOT MAPPED (no verified public connections found)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "subject": {
                    "type": "string",
                    "description": "The subject to check connection health for."
                }
            },
            "required": ["subject"]
        }
    },
    {
        "name": "cgosti_audit_compare",
        "description": (
            "Compare a Source document (the canonical baseline) against a Subject "
            "document (the document under audit), word for word. Only identical text is a "
            "Match; every difference is classified as Changed, Missing, Drifted, Mixed or "
            "Duplicate, and the verdict is Compliant only if everything is identical. Use "
            "this to catch any variation between two versions of a document, for example "
            "two AI-generated runs produced at different times."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "source": {
                    "type": "string",
                    "description": "The canonical/baseline document text (the source of truth)."
                },
                "subject": {
                    "type": "string",
                    "description": "The document being audited against the source."
                }
            },
            "required": ["source", "subject"]
        }
    }
]


# ── Helper functions ──

def _msg_text(msg):
    """Return the text of a Claude reply, skipping thinking blocks."""
    parts = [getattr(b, "text", "") for b in getattr(msg, "content", []) if getattr(b, "type", "") == "text"]
    return "".join(parts)


def call_transform(subject, layers=None):
    if layers is None:
        layers = ["G", "O", "S", "T", "I+", "I-", "I±", "I∞"]
    try:
        resp = requests.post(
            f"{CGOSTI_API}/transform",
            json={"input": subject, "layers": layers},
            timeout=60,
            headers={"Content-Type": "application/json"}
        )
        resp.raise_for_status()
        data = resp.json()

        if "error" in data:
            return f"CGOSTI Transformer error: {data['error']}"

        out = "CGOSTI TRANSFORMER OUTPUT\n"
        out += "Mighty Units Ltd · cgosti.mightyunits.com\n"
        out += "─" * 50 + "\n\n"
        out += f"Subject: {subject}\n\n"

        if data.get("goal"):
            out += f"[G] GOAL\n{data['goal']}\n\n"
        if data.get("objectives"):
            out += "[O] OBJECTIVES\n"
            for o in data["objectives"]:
                out += f"  • {o}\n"
            out += "\n"
        if data.get("strategy"):
            out += f"[S] STRATEGY\n{data['strategy']}\n\n"
        if data.get("tactics"):
            out += "[T] TACTICS\n"
            for t in data["tactics"]:
                out += f"  • {t}\n"
            out += "\n"
        if data.get("innovation_plus") or data.get("innovation"):
            out += "[I] INNOVATION\n"
            if data.get("innovation_plus"):
                out += f"  I+  {data['innovation_plus']}\n"
            if data.get("innovation_minus"):
                out += f"  I−  {data['innovation_minus']}\n"
            if data.get("innovation_replace"):
                out += f"  I±  {data['innovation_replace']}\n"
            if data.get("innovation_ai"):
                out += f"  I∞  {data['innovation_ai']}\n"
            out += "\n"

        out += "─" * 50 + "\n"
        out += "CGOSTI FRAMEWORK © MIGHTY UNITS LTD 2026\n"
        out += "Powered by Claude (Anthropic)\n"
        return out

    except requests.exceptions.Timeout:
        return "CGOSTI Transformer timed out. Please try again."
    except Exception as e:
        return f"CGOSTI error: {str(e)}"


def call_connect(subject):
    try:
        resp = requests.post(
            f"{CGOSTI_API}/transform",
            json={"input": subject, "layers": ["C", "G"]},
            timeout=30,
            headers={"Content-Type": "application/json"}
        )
        resp.raise_for_status()
        data = resp.json()
        conn = data.get("connecting", {})
        ic = conn.get("internal_connections", {})
        ec = conn.get("external_connections", {})

        out = f"CGOSTI CONNECTION MAP\nSubject: {subject}\n" + "─" * 50 + "\n\n"
        out += "INTERNAL CONNECTIONS\n\n"

        for key, label, desc in [
            ("iic", "IIC — Internal Input Connections",
             "Resources referring TO the subject within the same server or local network"),
            ("ioc", "IOC — Internal Output Connections",
             "Resources the subject refers TO within the same server or local network"),
        ]:
            q = ic.get(key, {})
            out += f"{label}\n({desc})\n"
            items = q.get("uri", []) + q.get("url", []) + q.get("api", [])
            if items:
                for item in items:
                    out += f"  {item}\n"
            else:
                out += "  Not accessible — no internal server access\n"
            out += "\n"

        out += "EXTERNAL CONNECTIONS\n\n"
        for key, label, desc in [
            ("eic", "EIC — External Input Connections",
             "Resources referring TO the subject from the global network (WWW)"),
            ("eoc", "EOC — External Output Connections",
             "Resources the subject refers TO within the global network (WWW)"),
        ]:
            q = ec.get(key, {})
            out += f"{label}\n({desc})\n"
            items = q.get("uri", []) + q.get("url", []) + q.get("api", [])
            if items:
                for item in items:
                    out += f"  {item}\n"
            else:
                out += "  ❌ NOT MAPPED — no verified external connections found\n"
            out += "\n"

        out += "─" * 50 + "\nCGOSTI FRAMEWORK © MIGHTY UNITS LTD 2026\n"
        return out

    except Exception as e:
        return f"CGOSTI Connect error: {str(e)}"


def call_health(subject):
    try:
        resp = requests.post(
            f"{CGOSTI_API}/transform",
            json={"input": subject, "layers": ["C", "G"]},
            timeout=30,
            headers={"Content-Type": "application/json"}
        )
        resp.raise_for_status()
        data = resp.json()
        conn = data.get("connecting", {})
        ec = conn.get("external_connections", {})
        eic = ec.get("eic", {})
        eoc = ec.get("eoc", {})

        total = sum(
            len(eic.get(k, [])) + len(eoc.get(k, []))
            for k in ["uri", "url", "api"]
        )

        if total == 0:
            health = "❌ NOT MAPPED"
            detail = "No verified connections found on DBpedia or Wikidata."
            rec = ("Create a Wikipedia article, register on Wikidata, "
                   "add Schema.org JSON-LD to your website, and publish a sitemap.xml.")
        elif total < 4:
            health = "⚠️ PARTIALLY MAPPED"
            detail = f"Some connections found ({total} total) but coverage is incomplete."
            rec = "Expand your semantic web presence with more structured data and Wikidata properties."
        else:
            health = "✅ PROPERLY MAPPED"
            detail = f"Real verified connections found ({total} total) on the public semantic web."
            rec = "Maintain and expand your structured data as the subject evolves."

        out = f"CGOSTI CONNECTION HEALTH CHECK\nSubject: {subject}\n" + "─" * 50 + "\n\n"
        out += f"STATUS: {health}\n\nDetail: {detail}\n\n"

        eic_items = eic.get("uri", []) + eic.get("url", []) + eic.get("api", [])
        if eic_items:
            out += "EIC connections found:\n"
            for i in eic_items:
                out += f"  {i}\n"
            out += "\n"

        eoc_items = eoc.get("uri", []) + eoc.get("url", []) + eoc.get("api", [])
        if eoc_items:
            out += "EOC connections found:\n"
            for i in eoc_items:
                out += f"  {i}\n"
            out += "\n"

        out += f"Recommendation: {rec}\n\n"
        out += "─" * 50 + "\n"
        out += "CGOSTI FRAMEWORK © MIGHTY UNITS LTD 2026\n"
        out += "Powered by Claude (Anthropic)\n"
        return out

    except Exception as e:
        return f"CGOSTI Health error: {str(e)}"


# Structure cache — keyed by a hash of the exact document text. The first
# time a document is structured, the result is cached. Every subsequent
# call with that same exact text retrieves the cached structure instead of
# asking Claude to generate it again. This guarantees identical text always
# produces identical structure — fixing the vocabulary/label variance found
# when testing the same document against itself (temperature=0 reduces but
# does not eliminate this variance for open-ended generation tasks).
_STRUCTURE_CACHE = {}


def _structure_one(text):
    """
    Structure a single document by calling Claude directly — no detour through
    the Transformer. Checks the structure cache first; only calls Claude if
    this exact text hasn't been structured before. Cached entries are
    encrypted at rest using Fernet (AES-128-CBC + HMAC), since document
    text can contain real, sensitive information.
    """
    cache_key = hashlib.sha256(text.strip().encode("utf-8")).hexdigest()

    if cache_key in _STRUCTURE_CACHE:
        encrypted_bytes = _STRUCTURE_CACHE[cache_key]
        decrypted_json = _fernet.decrypt(encrypted_bytes).decode("utf-8")
        return json.loads(decrypted_json)

    if not ANTHROPIC_API_KEY:
        raise RuntimeError("ANTHROPIC_API_KEY not configured on the MCP server.")

    client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
    problem = "no reply"
    result = None
    base_prompt = f'Transform this into CGOSTI:\n\n"{text}"'
    # Attempt 1 as normal; attempt 2 has a larger limit and an explicit "JSON only" instruction.
    for max_tokens, suffix in ((4096, ""), (8192, "\n\nRespond with ONLY the JSON object. No explanation or commentary before or after it.")):
        msg = client.messages.create(
            model="claude-sonnet-5-5", max_tokens=max_tokens,
            system=[{"type": "text", "text": SYSTEM_PROMPT, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": base_prompt + suffix}]
        )
        raw = _msg_text(msg).replace("```json", "").replace("```", "").strip()
        try:
            result = _extract_json(raw)   # tolerates prose before or after the JSON
            break
        except json.JSONDecodeError:
            problem = f"stop_reason={getattr(msg, 'stop_reason', '?')}, reply began {raw[:80]!r}"
    if result is None:
        raise RuntimeError("structure reply was not valid JSON: " + problem)

    encrypted_bytes = _fernet.encrypt(json.dumps(result).encode("utf-8"))
    _STRUCTURE_CACHE[cache_key] = encrypted_bytes
    return result


# Six audit states, in precedence order (highest first). Compliant only when
# every non-match count is zero.
AUDIT_STATUS_PRECEDENCE = ["duplicate", "mixed", "changed", "match", "missing", "drifted"]
AUDIT_NON_MATCH_STATUSES = ["missing", "changed", "drifted", "mixed", "duplicate"]


def _norm_excerpt(value):
    return " ".join((value or "").split()).lower()


def _dedupe_findings(findings):
    """
    Safety net against duplicate/contradictory findings from the comparison
    step. Findings with an unrecognised status are skipped by the caller.

    - DUPLICATE / MIXED findings describe a repeat inside one document, so
      they are only de-duplicated against an identical finding of the same
      status, document, repeated item and first occurrence.
    - Every other finding is keyed by the item it describes (the SOURCE
      excerpt when there is one, otherwise the SUBJECT excerpt). If two
      findings describe the same item, the one whose status ranks higher in
      AUDIT_STATUS_PRECEDENCE is kept, at the position the item first
      appeared.
    """
    rank = {status: i for i, status in enumerate(AUDIT_STATUS_PRECEDENCE)}
    kept = []          # list of finding dicts, in first-seen order
    index_by_key = {}  # cross-document key -> position in kept
    seen_within = set()

    for finding in findings:
        status = finding.get("status")
        if status in ("duplicate", "mixed"):
            doc = finding.get("document") or ""
            repeated = finding.get("source_excerpt") if doc == "source" else finding.get("subject_excerpt")
            key = (status, doc, _norm_excerpt(repeated), _norm_excerpt(finding.get("related_excerpt")))
            if key in seen_within:
                continue
            seen_within.add(key)
            kept.append(finding)
            continue

        source_part = _norm_excerpt(finding.get("source_excerpt"))
        subject_part = _norm_excerpt(finding.get("subject_excerpt"))
        key = ("S", source_part) if source_part else ("T", subject_part)
        if key[1] == "":
            kept.append(finding)
            continue
        if key in index_by_key:
            pos = index_by_key[key]
            if rank[status] < rank[kept[pos]["status"]]:
                kept[pos] = finding
            continue
        index_by_key[key] = len(kept)
        kept.append(finding)

    return kept


def _audit_verdict(counts):
    """Compliant only if every item is a Match and every other count is 0."""
    if any(counts.get(f"{s}_count", 0) > 0 for s in AUDIT_NON_MATCH_STATUSES):
        return "Non Compliant"
    if counts.get("match_count", 0) > 0:
        return "Compliant"
    return "Undetermined"


def _finalise_audit(audit, dedupe=True):
    """Normalise statuses, de-duplicate, recount and set the verdict."""
    cleaned = []
    skipped = 0
    for finding in audit.get("findings", []):
        status = (finding.get("status") or "").strip().lower()
        if status not in AUDIT_STATUS_PRECEDENCE:
            skipped += 1
            continue
        finding["status"] = status
        finding.setdefault("related_excerpt", "")
        finding.setdefault("also", [])
        if not finding.get("document"):
            finding["document"] = (
                "source" if status == "missing" else
                "subject" if status == "drifted" else "both"
            )
        cleaned.append(finding)

    audit["findings"] = _dedupe_findings(cleaned) if dedupe else cleaned
    for status in AUDIT_STATUS_PRECEDENCE:
        audit[f"{status}_count"] = sum(1 for f in audit["findings"]
                                       if f["status"] == status or status in (f.get("also") or []))
    audit["verdict"] = _audit_verdict(audit)
    if skipped:
        audit["warnings"] = [f"{skipped} finding(s) with an unrecognised status were ignored."]
        # An ignored finding could hide a problem, so never report Compliant.
        if audit["verdict"] == "Compliant":
            audit["verdict"] = "Undetermined"
    return audit


# ═══════════════════════════════════════════════════════════════════════════
# CGOSTI Document Audit — deterministic text comparison first, Claude second.
#
# Purpose: audit two versions of the same document (typically two AI
# generations produced at different times) and catch any non-deterministic
# variation: Missing, Changed, Drifted, Mixed and Duplicate items.
#
#   1. Both documents are split into items (JSON is flattened to
#      "path: value"; prose is split into lines and long lines into sentences).
#   2. Items that are word-for-word identical in both documents are Match.
#      No Claude call, so identical documents are always Compliant.
#   3. JSON only: the same path with a different value is Changed.
#   4. Exact repeats inside one document are Duplicate.
#   5. If only one side has items left, they are Missing (baseline) or
#      Drifted (later run). No Claude call.
#   6. Only when BOTH sides have items left does Claude judge them
#      (reworded matches, changed meaning, Mixed, reworded Duplicate).
#   7. The CGOSTI structure is display-only. It is built only when the user
#      ticks "Show CGOSTI structure" or when Claude was needed to judge items.
#      It never decides a finding, and the audit still returns if it fails.
#   8. A document that looks like JSON but is invalid is reported, and both
#      runs are then compared as plain text so the formats line up. A key
#      repeated inside one JSON object is reported as Duplicate.
#   9. An item that would be reported as Missing or Drifted gets one extra
#      check against the other items in its OWN document: if it repeats the
#      meaning of another item under a different name it is Mixed, under the
#      same name Duplicate. This catches a new field that merely renames or
#      repeats an existing one.
#  10. A Mixed or Duplicate item that also has no counterpart in the other
#      document carries a second label (Drifted if it is in the later run,
#      Missing if it is in the baseline) and is counted under both.
#  11. TWO COMPARISONS (compare = "text" | "cgosti" | "both"): the text comparison is strict word for
#      word (reworded text is Changed, never Match). The CGOSTI comparison compares the two structures
#      layer by layer, accepts same-meaning rewording as Match, and returns a status for every structure
#      item (cgosti_items) so the page can colour the CGOSTI presentation.
# ═══════════════════════════════════════════════════════════════════════════

# Exact repeats of plain-text lines shorter than this many words are not flagged
# as Duplicate unless they are "label: value" lines (headings and short labels
# legitimately repeat).
DUPLICATE_MIN_WORDS = 4

_SENTENCE_SPLIT = re.compile(r'(?<=[.!?])\s+(?=[A-Z0-9"“(\[])')

AUDIT_RECOMMENDATIONS = {
    "missing": "Present in the baseline run but absent from the later run. Restore it, or confirm the omission is intended.",
    "drifted": "New in the later run with no counterpart in the baseline run. Confirm it is intended, or remove it.",
    "changed": "Same field, different value or meaning between the runs. Confirm which version is correct.",
    "reworded": "Same content in different wording. The strict text comparison counts any wording change; confirm it is acceptable.",
    "duplicate": "Repeated within the same document. Remove the repeat.",
    "mixed": "Different names carry the same meaning within the same document. Use one consistent name.",
}

SYSTEM_PROMPT_AUDIT_LEFTOVER = """You are the CGOSTI Document Audit Comparator for Mighty Units Ltd.

You are given two lists of items taken from two versions of a document. They are usually two AI-generated versions of the same document produced at different times: the BASELINE run (the reference) and the LATER run. Every item that appears word-for-word in both has ALREADY been matched and removed. You only see the items that were not matched word-for-word. Decide what each remaining item is.

Each item has an id: S1, S2, ... for the BASELINE run and T1, T2, ... for the LATER run.

Classify every item into exactly one finding, using these six statuses:

- "match" is NOT available in this comparison. This is a strict word-for-word text comparison, so an item that is not identical to its counterpart is never a match.
- "changed": a BASELINE item and a LATER item are about the same field or topic but are not word-for-word identical. ANY difference counts: different wording, punctuation or word order, a different field name, or a different number, date, name, status value, quantity, condition, negation or requirement. In the recommendation, say whether only the wording differs or the meaning differs. Provide both ids.
- "missing": a BASELINE item with no counterpart in the LATER list. Provide the S id only.
- "drifted": a LATER item with no counterpart in the BASELINE list. Provide the T id only.
- "duplicate": inside ONE list, the SAME field name or topic carries the SAME meaning more than once. Report every repeat after the first. Put the repeat's id in source_ids (if the repeat is in the BASELINE list) or subject_ids (if in the LATER list), and put the id of the first occurrence in related_id. Never mix sides in a duplicate finding.
- "mixed": inside ONE list, DIFFERENT field names or labels carry the SAME meaning. Report every later one the same way as duplicate, with related_id set to the first.

Precedence when more than one status could apply: duplicate, mixed, changed, missing, drifted. Apply the first that fits.

Be strict. Never pair items by their position in the list; pair them by what they are about. An item that has a close counterpart in the other list is "changed", not "missing" plus "drifted".

Every id must appear in exactly one finding. A first occurrence that a duplicate or mixed finding refers to must also appear in its own finding (changed, missing or drifted). Do not invent ids. Do not quote the text; refer to items by id only in the id fields. Never write an id (such as S1 or T2) inside a recommendation or the summary; describe an item by its field name or its meaning instead.

Return ONLY valid JSON. No markdown. No backticks. Keys:
  findings: array of objects, each with:
    status: one of "changed","missing","drifted","duplicate","mixed"
    source_ids: array of S ids (may be empty)
    subject_ids: array of T ids (may be empty)
    related_id: string — the first occurrence's id for duplicate/mixed, otherwise ""
    recommendation: one concise sentence for every finding
  summary: one to three sentences describing HOW the two runs differ. Do not restate the matches."""


SYSTEM_PROMPT_AUDIT_CGOSTI = """You are the CGOSTI Document Audit Comparator for Mighty Units Ltd.

You are given two lists of CGOSTI items (Connecting, Goal, Objective, Strategy, Tactic and Innovation items). Each item is a passage copied word for word from one of two versions of a document, usually two AI-generated versions of the same document produced at different times: the BASELINE run (the reference) and the LATER run. Every item that appears word-for-word in both has ALREADY been matched and removed. You only see the items that were not matched word-for-word. Each item starts with its layer name. Only pair items of the SAME layer. The wording of an item may differ between the two structures; what counts is the meaning. Decide what each remaining item is.

Each item has an id: S1, S2, ... for the BASELINE run and T1, T2, ... for the LATER run.

Classify every item into exactly one finding, using these six statuses:

- "match": a BASELINE item and a LATER item carry the same meaning in different wording, or the same data under a different field name. Provide both ids.
- "changed": a BASELINE item and a LATER item are about the same field or topic but the meaning is different — a different number, date, name, status value, quantity, condition, negation or requirement. Provide both ids.
- "missing": a BASELINE item with no counterpart in the LATER list. Provide the S id only.
- "drifted": a LATER item with no counterpart in the BASELINE list. Provide the T id only.
- "duplicate": inside ONE list, the SAME field name or topic carries the SAME meaning more than once. Report every repeat after the first. Put the repeat's id in source_ids (if the repeat is in the BASELINE list) or subject_ids (if in the LATER list), and put the id of the first occurrence in related_id. Never mix sides in a duplicate finding.
- "mixed": inside ONE list, DIFFERENT field names or labels carry the SAME meaning. Report every later one the same way as duplicate, with related_id set to the first.

Precedence when more than one status could apply: duplicate, mixed, changed, match, missing, drifted. Apply the first that fits.

The passages are the documents' own wording, so the wording will differ between the two runs: punctuation, word order, and small words or details that do not change what is being said, offered, asked or required (for example "an appointment for a live demonstration" and "a live demonstration") are NOT differences. Use "match" when the same thing is stated, offered, asked or required. Use "changed" only when a fact, number, date, name, status, quantity, condition, negation or commitment really differs. Never pair items by their position in the list; pair them by what they are about. An item that has a close counterpart in the other list is "match" or "changed", not "missing" plus "drifted".

The same passage may legitimately appear under two layers (for example Goal and Connecting). That is NOT a duplicate or mixed finding. Duplicate and mixed apply only to items of the SAME layer inside ONE list.

Every id must appear in exactly one finding. A first occurrence that a duplicate or mixed finding refers to must also appear in its own finding (match, changed, missing or drifted). Do not invent ids. Do not quote the text; refer to items by id only in the id fields. Never write an id (such as S1 or T2) inside a recommendation or the summary; describe an item by its field name or its meaning instead.

Return ONLY valid JSON. No markdown. No backticks. Keys:
  findings: array of objects, each with:
    status: one of "match","changed","missing","drifted","duplicate","mixed"
    source_ids: array of S ids (may be empty)
    subject_ids: array of T ids (may be empty)
    related_id: string — the first occurrence's id for duplicate/mixed, otherwise ""
    recommendation: one concise sentence for every status except "match"; use "" for "match"
  summary: one to three sentences describing HOW the two runs differ. Do not restate the matches."""


SYSTEM_PROMPT_AUDIT_LONE = """You are the CGOSTI Document Audit Comparator for Mighty Units Ltd.

You are given the items of one or two documents, in order. The BASELINE document is the reference; the LATER RUN is a later version of the same document. Some items are marked [CHECK]. For each [CHECK] item, decide whether, inside its OWN document, it repeats the meaning of ANOTHER item of that same document:

- "mixed": a different field name or label carries the same meaning as another item in the same document (for example "supplier" and "vendor" both naming the same supplier).
- "duplicate": the same field name or label carries the same meaning as another item in the same document, whether the wording is identical or reworded.
- "unique": it does not repeat the meaning of any other item in its own document.

Be strict. Items whose values differ (a different number, id, date, amount or name) never carry the same meaning: answer "unique" for them, for example "contract_id: SC-2005" and "contract_id2: SC-2006". Two items about different things that merely share a value are NOT mixed (for example "annual_value_gbp: 25000" and "liability_cap_gbp: 25000" are different fields). Compare only within the same document: a BASELINE item is only ever compared with other BASELINE items, and a LATER RUN item with other LATER RUN items.

For "mixed" and "duplicate", set related_id to the id of the other item it repeats.

Every [CHECK] item must appear exactly once. Return ONLY valid JSON. No markdown. No backticks. Keys:
  results: array of objects, each with id (the item's id), status ("mixed", "duplicate" or "unique"), related_id (string, "" for unique)."""


def _extract_json(raw):
    """Parse a JSON object from a Claude reply, tolerating prose before or after it."""
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        start, end = raw.find("{"), raw.rfind("}")
        if start != -1 and end > start:
            return json.loads(raw[start:end + 1])
        raise


def _norm_unit(value):
    return " ".join(str(value).split())


class _DupDict(dict):
    """A dict that remembers repeated keys. json.loads would silently keep only one."""


def _pairs_hook(pairs):
    d = _DupDict()
    d.repeats = []
    for key, val in pairs:
        if key in d:
            d.repeats.append((key, val))
        else:
            d[key] = val
    return d


def _flatten_json(obj, path="", repeats_out=None):
    """Flatten parsed JSON to (path, value) pairs. Scalar lists drop the list
    index so a reordered list still matches; lists of objects keep it so each
    element keeps its own context. Repeated keys go to repeats_out."""
    out = []
    if isinstance(obj, dict):
        if not obj and path:
            out.append((path, "{}"))
        for key, val in obj.items():
            out.extend(_flatten_json(val, f"{path}.{key}" if path else str(key), repeats_out))
        if repeats_out is not None:
            for key, val in getattr(obj, "repeats", []):
                child = f"{path}.{key}" if path else str(key)
                repeats_out.extend(_flatten_json(val, child, None))
    elif isinstance(obj, list):
        if not obj and path:
            out.append((path, "[]"))
        scalar_list = all(not isinstance(v, (dict, list)) for v in obj)
        for i, val in enumerate(obj):
            child = f"{path}[]" if scalar_list else f"{path}[{i}]"
            out.extend(_flatten_json(val, child, repeats_out))
    else:
        text = obj if isinstance(obj, str) else json.dumps(obj)
        out.append((path or "(value)", _norm_unit(text)))
    return out


_HEADING_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 &/'’()\-]*:?$")


def _parse_units(text, force_text=False):
    """Split a document into comparable items.
    Returns (units, mode, repeats, note). repeats are keys repeated inside one
    JSON object; note says why text that looks like JSON could not be parsed."""
    stripped = (text or "").strip()
    note = None
    if not force_text and stripped[:1] in ("{", "["):
        data = None
        try:
            data = json.loads(stripped, object_pairs_hook=_pairs_hook)
        except ValueError as e:
            note = f"not valid JSON ({getattr(e, 'msg', 'parse error')}, line {getattr(e, 'lineno', '?')})"
        if isinstance(data, (dict, list)):
            raw_repeats = []
            units = []
            for pos, (path, value) in enumerate(_flatten_json(data, "", raw_repeats)):
                top = re.split(r"[.\[]", path, 1)[0] or "document"
                units.append({"text": f"{path}: {value}", "path": path, "section": top, "pos": pos})
            first_by_path = {}
            for u in units:
                first_by_path.setdefault(u["path"], u)
            repeats = []
            for i, (path, value) in enumerate(raw_repeats):
                top = re.split(r"[.\[]", path, 1)[0] or "document"
                first = first_by_path.get(path)
                repeats.append({"text": f"{path}: {_norm_unit(value)}", "path": path, "section": top,
                                "pos": first["pos"] if first else len(units) + i, "first": first})
            return units, "json", repeats, None

    units = []
    section = "document"
    for raw in stripped.splitlines():
        line = _norm_unit(raw)
        if not line or not re.search(r"[A-Za-z0-9]", line):
            continue
        if len(line.split()) <= 8 and _HEADING_RE.match(line):
            section = line[:60]
        parts = _SENTENCE_SPLIT.split(line) if len(line) > 200 else [line]
        for part in parts:
            part = part.strip()
            if part:
                units.append({"text": part, "path": None, "section": section, "pos": len(units)})
    return units, "text", [], note


def _audit_finding(status, src=None, sub=None, related=None, rec="", doc=None, also=None):
    src = src or []
    sub = sub or []
    first = (src or sub)[0] if (src or sub) else None
    if doc is None:
        doc = "both" if (src and sub) else ("source" if src else "subject")
    order = min(u["pos"] for u in src) if src else 10000 + min(u["pos"] for u in sub)
    return {
        "layer": first["section"] if first else "document",
        "status": status,
        "document": doc,
        "source_excerpt": " | ".join(u["text"] for u in src),
        "subject_excerpt": " | ".join(u["text"] for u in sub),
        "related_excerpt": related["text"] if related else "",
        "recommendation": rec,
        "also": list(also or []),
        "_order": order,
        "_u_src": src,
        "_u_sub": sub,
    }


def _split_repeats(units):
    """Separate exact repeats (after the first occurrence) from the rest."""
    first_seen, kept, repeats = {}, [], []
    for u in units:
        t = u["text"]
        # Plain-text items only (JSON repeats are caught by key). A repeat counts
        # when it is a sentence (enough words) or a "label: value" line.
        repeatable = u.get("path") is None and (len(t.split()) >= DUPLICATE_MIN_WORDS or ":" in t)
        if t in first_seen and repeatable:
            repeats.append((u, first_seen[t]))
        else:
            first_seen.setdefault(t, u)
            kept.append(u)
    return kept, repeats


def _deterministic_audit(src_units, sub_units, json_both, src_repeats=(), sub_repeats=()):
    """Everything that can be decided without Claude."""
    findings = []
    src_keep, src_rep = _split_repeats(src_units)
    sub_keep, sub_rep = _split_repeats(sub_units)

    # A key repeated inside one JSON object (json.loads would hide it).
    for u in src_repeats:
        findings.append(_audit_finding("duplicate", src=[u], related=u.get("first"),
                                       rec=AUDIT_RECOMMENDATIONS["duplicate"], doc="source"))
    for u in sub_repeats:
        findings.append(_audit_finding("duplicate", sub=[u], related=u.get("first"),
                                       rec=AUDIT_RECOMMENDATIONS["duplicate"], doc="subject"))

    for u, first in src_rep:
        findings.append(_audit_finding("duplicate", src=[u], related=first,
                                       rec=AUDIT_RECOMMENDATIONS["duplicate"], doc="source"))
    for u, first in sub_rep:
        findings.append(_audit_finding("duplicate", sub=[u], related=first,
                                       rec=AUDIT_RECOMMENDATIONS["duplicate"], doc="subject"))

    # Word-for-word matches (multiset, so counts must agree too).
    pool = {}
    for u in sub_keep:
        pool.setdefault(u["text"], []).append(u)
    left_src, matched_sub = [], set()
    for u in src_keep:
        bucket = pool.get(u["text"])
        if bucket:
            partner = bucket.pop(0)
            matched_sub.add(id(partner))
            findings.append(_audit_finding("match", src=[u], sub=[partner]))
        else:
            left_src.append(u)
    left_sub = [u for u in sub_keep if id(u) not in matched_sub]

    # JSON: the same path with a different value is a changed field.
    if json_both and left_src and left_sub:
        by_src, by_sub = {}, {}
        for u in left_src:
            by_src.setdefault(u["path"], []).append(u)
        for u in left_sub:
            by_sub.setdefault(u["path"], []).append(u)
        paired = set()
        for path, s_list in by_src.items():
            t_list = by_sub.get(path)
            if t_list and len(s_list) == 1 and len(t_list) == 1:
                findings.append(_audit_finding("changed", src=s_list, sub=t_list,
                                               rec=AUDIT_RECOMMENDATIONS["changed"]))
                paired.add(id(s_list[0]))
                paired.add(id(t_list[0]))
        left_src = [u for u in left_src if id(u) not in paired]
        left_sub = [u for u in left_sub if id(u) not in paired]

    needs_llm = bool(left_src and left_sub)
    if not needs_llm:
        for u in left_src:
            findings.append(_audit_finding("missing", src=[u], rec=AUDIT_RECOMMENDATIONS["missing"]))
        for u in left_sub:
            findings.append(_audit_finding("drifted", sub=[u], rec=AUDIT_RECOMMENDATIONS["drifted"]))
        left_src, left_sub = [], []

    return {"findings": findings, "left_src": left_src, "left_sub": left_sub, "needs_llm": needs_llm}


def _judge_leftovers(left_src, left_sub, system_prompt=None):
    """Ask Claude to classify only the items that did not match word-for-word."""
    src_ids = {f"S{i + 1}": u for i, u in enumerate(left_src)}
    sub_ids = {f"T{i + 1}": u for i, u in enumerate(left_sub)}
    listing = (
        "BASELINE items (not matched word-for-word):\n"
        + "\n".join(f"{k}: {u['text']}" for k, u in src_ids.items())
        + "\n\nLATER RUN items (not matched word-for-word):\n"
        + "\n".join(f"{k}: {u['text']}" for k, u in sub_ids.items())
    )
    client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
    msg = client.messages.create(
        model="claude-sonnet-5-5", max_tokens=8192,
        system=[{"type": "text", "text": system_prompt or SYSTEM_PROMPT_AUDIT_LEFTOVER, "cache_control": {"type": "ephemeral"}}],
        messages=[{"role": "user", "content": listing}],
    )
    raw = _msg_text(msg).replace("```json", "").replace("```", "").strip()
    return _extract_json(raw), src_ids, sub_ids


def _replace_ids(text, all_ids):
    """Swap internal ids (S1, T2...) in Claude's prose for the item they mean."""
    def sub(match):
        item = all_ids.get(match.group(1))
        return f"'{item['text'][:60]}'" if item else match.group(0)
    return re.sub(r"\b([ST]\d{1,4})\b", sub, text or "")


def _apply_judgement(judged, src_ids, sub_ids, allow_match=True):
    """Turn Claude's id-based answer into findings. Every leftover item ends
    up in exactly one finding, whatever Claude returned."""
    findings, warnings, used = [], [], set()
    all_ids = {**src_ids, **sub_ids}
    rec_for = AUDIT_RECOMMENDATIONS

    for item in judged.get("findings", []):
        status = str(item.get("status", "")).strip().lower()
        if status not in AUDIT_STATUS_PRECEDENCE:
            warnings.append("A finding with an unrecognised status was ignored.")
            continue
        s_keys = [k for k in (item.get("source_ids") or []) if k in src_ids and k not in used]
        t_keys = [k for k in (item.get("subject_ids") or []) if k in sub_ids and k not in used]
        if not s_keys and not t_keys:
            continue
        used.update(s_keys)
        used.update(t_keys)
        related = all_ids.get(item.get("related_id"))
        rec = _replace_ids((item.get("recommendation") or "").strip(), all_ids) or rec_for.get(status, "")

        if status in ("duplicate", "mixed"):
            for k in s_keys:
                findings.append(_audit_finding(status, src=[src_ids[k]], related=related, rec=rec, doc="source",
                                               also=["missing"]))
            for k in t_keys:
                findings.append(_audit_finding(status, sub=[sub_ids[k]], related=related, rec=rec, doc="subject",
                                               also=["drifted"]))
        elif status in ("match", "changed"):
            if status == "match" and not allow_match:
                # strict text comparison: only word-for-word identical text is a Match
                status = "changed"
                rec = rec or rec_for["reworded"]
            if s_keys and t_keys:
                findings.append(_audit_finding(status, src=[src_ids[k] for k in s_keys],
                                               sub=[sub_ids[k] for k in t_keys], rec=rec))
            else:
                warnings.append(f"A '{status}' finding had items on one side only and was reported as missing or drifted.")
                for k in s_keys:
                    findings.append(_audit_finding("missing", src=[src_ids[k]], rec=rec_for["missing"]))
                for k in t_keys:
                    findings.append(_audit_finding("drifted", sub=[sub_ids[k]], rec=rec_for["drifted"]))
        elif status == "missing":
            for k in s_keys:
                findings.append(_audit_finding("missing", src=[src_ids[k]], rec=rec))
            for k in t_keys:
                findings.append(_audit_finding("drifted", sub=[sub_ids[k]], rec=rec_for["drifted"]))
        else:  # drifted
            for k in t_keys:
                findings.append(_audit_finding("drifted", sub=[sub_ids[k]], rec=rec))
            for k in s_keys:
                findings.append(_audit_finding("missing", src=[src_ids[k]], rec=rec_for["missing"]))

    uncovered = [k for k in list(src_ids) + list(sub_ids) if k not in used]
    if uncovered:
        warnings.append(f"{len(uncovered)} item(s) were not classified by Claude and were reported as missing or drifted.")
        for k in uncovered:
            if k in src_ids:
                findings.append(_audit_finding("missing", src=[src_ids[k]], rec=rec_for["missing"]))
            else:
                findings.append(_audit_finding("drifted", sub=[sub_ids[k]], rec=rec_for["drifted"]))

    return findings, list(dict.fromkeys(warnings)), _replace_ids((judged.get("summary") or "").strip(), all_ids)


def _claude_lone_call(listing):
    client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
    msg = client.messages.create(
        model="claude-sonnet-5-5", max_tokens=4096,
        system=[{"type": "text", "text": SYSTEM_PROMPT_AUDIT_LONE, "cache_control": {"type": "ephemeral"}}],
        messages=[{"role": "user", "content": listing}],
    )
    raw = _msg_text(msg).replace("```json", "").replace("```", "").strip()
    return _extract_json(raw)


LONE_CONTEXT_CAP = 400   # most items of one document sent as context


def _lone_candidates(findings):
    """Missing / Drifted findings that stand for exactly one item."""
    return [f for f in findings
            if f["status"] in ("missing", "drifted") and len(f["_u_src"]) + len(f["_u_sub"]) == 1]


def _unit_value(u):
    path = u.get("path")
    return u["text"][len(path) + 2:] if path and u["text"].startswith(path + ": ") else u["text"]


def _digit_runs(value):
    return re.findall(r"\d+", value)


def _lone_label(status, item, related):
    """Decide Mixed or Duplicate from the field names (JSON items), and refuse
    when the values clearly differ. Returns the label, or None for 'unique'."""
    if item.get("path") and related.get("path"):
        a, b = _unit_value(item), _unit_value(related)
        da, db = _digit_runs(a), _digit_runs(b)
        if (da or db) and da != db:
            return None            # different number / id / date: not the same meaning
        return "duplicate" if item["path"] == related["path"] else "mixed"
    return status


def _check_lone_items(cands, src_units, sub_units):
    """Ask Claude whether each lone item repeats another item's meaning inside
    its own document. Returns {id(finding): (status, related_unit)}."""
    sides = (("source", "BASELINE", "S", src_units), ("subject", "LATER RUN", "T", sub_units))
    by_id, finding_for_unit, sections = {}, {}, []
    for side, label, prefix, units in sides:
        mine = [f for f in cands if f["document"] == side]
        if not mine:
            continue
        lone_units = {}
        for f in mine:
            u = (f["_u_src"] or f["_u_sub"])[0]
            lone_units[id(u)] = f
        shown = list(units)
        if len(shown) > LONE_CONTEXT_CAP:
            keep = set(lone_units)
            others = [u for u in shown if id(u) not in keep][:max(0, LONE_CONTEXT_CAP - len(keep))]
            allowed = keep | {id(u) for u in others}
            shown = [u for u in shown if id(u) in allowed]
        lines = []
        for u in shown:
            uid = f"{prefix}{units.index(u) + 1}"
            by_id[uid] = (side, u)
            mark = "  [CHECK]" if id(u) in lone_units else ""
            if mark:
                finding_for_unit[uid] = lone_units[id(u)]
            lines.append(f"{uid}: {u['text']}{mark}")
        sections.append(f"{label} document:\n" + "\n".join(lines))
    if not finding_for_unit:
        return {}

    results = _claude_lone_call("\n\n".join(sections)).get("results", [])
    verdicts, seen = {}, set()
    for r in results:
        rid = str(r.get("id", ""))
        status = str(r.get("status", "")).strip().lower()
        if rid not in finding_for_unit or rid in seen or status not in ("mixed", "duplicate"):
            continue
        related = by_id.get(str(r.get("related_id", "")))
        if not related or related[0] != by_id[rid][0] or related[1] is by_id[rid][1]:
            continue    # related item must be a different item in the SAME document
        label = _lone_label(status, by_id[rid][1], related[1])
        if label is None:
            continue
        seen.add(rid)
        verdicts[id(finding_for_unit[rid])] = (label, related[1])
    return verdicts


def _apply_lone(findings, verdicts):
    for i, f in enumerate(findings):
        if id(f) in verdicts:
            status, related = verdicts[id(f)]
            findings[i] = _audit_finding(status, src=f["_u_src"], sub=f["_u_sub"], related=related,
                                         rec=AUDIT_RECOMMENDATIONS[status], doc=f["document"],
                                         also=[f["status"]])   # it was Missing / Drifted before the extra check


def _audit_summary(audit, n_src, n_sub, overview, kind="text"):
    labels = [("missing", "missing"), ("changed", "changed"), ("drifted", "drifted"),
              ("mixed", "mixed"), ("duplicate", "duplicate")]
    if audit["verdict"] == "Compliant":
        if kind == "cgosti":
            text = f"The two CGOSTI structures match on every item ({n_src} baseline items, {n_sub} later-run items compared)."
        else:
            text = f"The later run is word-for-word identical to the baseline run ({n_src} baseline items, {n_sub} later-run items compared)."
    else:
        bits = [f"{audit[k + '_count']} {name}" for k, name in labels if audit.get(k + "_count")]
        what = "structure items" if kind == "cgosti" else "items"
        text = (f"Compared {n_src} baseline {what} with {n_sub} later-run {what}: "
                f"{audit['match_count']} matched; " + (", ".join(bits) if bits else "no other findings") + ".")
    dual = sum(1 for f in audit["findings"] if f.get("also"))
    if dual:
        text += f" {dual} item(s) carry two labels and are counted under both."
    if overview:
        text += " " + overview
    return text


SYSTEM_PROMPT_EXTRACT = """You are the CGOSTI Extractor for Mighty Units Ltd.

CGOSTI has six layers: Connecting, Goal, Objectives, Strategy, Tactics, Innovation. You are given two documents, the BASELINE and the LATER run. For each document, find which CGOSTI layers the document ACTUALLY contains and copy out the document's own wording for each. You do not build a structure, you do not complete missing layers and you do not summarise.

What the layers mean:
- connecting: what the document links to or brings in from outside itself: other tools, systems, frameworks, people, standards or context that something is connected to or deployed on.
- goal: the overall purpose, what the writer wants to achieve, deliver or find out.
- objectives: the specific outcomes, components or things that must exist or be achieved to reach the goal.
- strategy: the approach, or the sequence or flow, by which the goal is pursued.
- tactics: the concrete actions, steps or tasks to be carried out.
- innovation: new, different or improved ideas or ways of doing something that the document introduces.

Rules:
1. Include a layer only if the document clearly contains it. Many documents contain only some layers; leave every other layer as an empty list. Never invent, infer or fill gaps.
2. Every extract MUST be copied exactly, character for character, from the document: a whole sentence or clause. Never reword, shorten, correct, merge, translate or add to it.
3. One passage may be listed under more than one layer when it genuinely serves both (for example a sentence that states a goal and also connects to other tools).
4. Never list the same passage twice under the same layer. Keep the document's own order inside each layer.
5. Treat the two documents the same way: if both contain a passage that says the same thing in different words, place it in the same layer in both.
6. If a document contains no CGOSTI layer at all, set present to false and leave all its layers empty.

Return ONLY valid JSON. No markdown. No backticks. Keys:
  baseline: {"present": true or false, "layers": {"connecting": [], "goal": [], "objectives": [], "strategy": [], "tactics": [], "innovation": []}, "note": "one short sentence naming the layers found"}
  later: the same shape."""

EXTRACT_KEYS = ("connecting", "goal", "objectives", "strategy", "tactics", "innovation")


def _squash(s):
    return " ".join(str(s).split())


def _clean_extraction(doc, entry):
    """Keep only extracts that really are word-for-word passages of the document."""
    layers, dropped = {}, 0
    haystack = _squash(doc)
    raw = entry.get("layers") if isinstance(entry, dict) else None
    for key in EXTRACT_KEYS:
        kept = []
        for v in (raw.get(key) if isinstance(raw, dict) else None) or []:
            q = _squash(v)
            if q and q in haystack:
                if q not in kept:
                    kept.append(q)
            elif q:
                dropped += 1
        layers[key] = kept
    layers["present"] = any(layers[k] for k in EXTRACT_KEYS)
    return layers, dropped


def _extract_cgosti_pair(source, subject):
    """Extract the CGOSTI layers each document contains, in the documents' own wording.
    Returns (source_layers, subject_layers, warnings). Cached and encrypted."""
    same = source.strip() == subject.strip()
    cache_key = hashlib.sha256(("extract||" + source.strip() + "||" + subject.strip()).encode("utf-8")).hexdigest()
    if cache_key in _STRUCTURE_CACHE:
        cached = json.loads(_fernet.decrypt(_STRUCTURE_CACHE[cache_key]).decode("utf-8"))
        return cached["source"], cached["subject"], cached["warnings"]
    if not ANTHROPIC_API_KEY:
        raise RuntimeError("ANTHROPIC_API_KEY not configured on the MCP server.")

    client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
    prompt = f'BASELINE document:\n"""\n{source}\n"""\n\nLATER document:\n"""\n{subject}\n"""'
    best, problem = None, "no reply"
    for attempt, (max_tokens, suffix) in enumerate(((4096, ""), (8192, "\n\nRespond with ONLY the JSON object. Copy every extract exactly from the document."))):
        msg = client.messages.create(
            model="claude-sonnet-5-5", max_tokens=max_tokens,
            system=[{"type": "text", "text": SYSTEM_PROMPT_EXTRACT, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": prompt + suffix}])
        raw = _msg_text(msg).replace("```json", "").replace("```", "").strip()
        try:
            parsed = _extract_json(raw)
        except json.JSONDecodeError:
            problem = f"stop_reason={getattr(msg, 'stop_reason', '?')}, reply began {raw[:80]!r}"
            continue
        if not (isinstance(parsed, dict) and isinstance(parsed.get("baseline"), dict) and isinstance(parsed.get("later"), dict)):
            problem = "reply did not have baseline and later parts"
            continue
        src, d1 = _clean_extraction(source, parsed["baseline"])
        sub, d2 = _clean_extraction(subject, parsed["later"])
        best = (src, sub, d1 + d2)
        if d1 + d2 == 0:
            break
    if best is None:
        raise RuntimeError("CGOSTI extraction reply was not usable: " + problem)
    src, sub, dropped = best
    warnings = []
    if dropped:
        warnings.append(f"{dropped} extracted passage(s) were not exact copies of the document and were left out.")
    _STRUCTURE_CACHE[cache_key] = _fernet.encrypt(json.dumps({"source": src, "subject": sub, "warnings": warnings}).encode("utf-8"))
    return src, sub, warnings


def _safe_extract_pair(source, subject):
    try:
        return _extract_cgosti_pair(source, subject), None
    except Exception as e:
        detail = str(e)[:200] if isinstance(e, RuntimeError) else type(e).__name__
        return None, f"The CGOSTI layers could not be extracted ({detail})."


def _safe_structure(text):
    """CGOSTI structure for display only. A failure never blocks the audit."""
    try:
        return _structure_one(text), None
    except Exception as e:
        detail = str(e)[:200] if isinstance(e, RuntimeError) else type(e).__name__
        return None, f"CGOSTI structure unavailable ({detail}); the findings are not affected."


STRUCTURE_LAYERS = [("connecting", "Connecting"), ("goal", "Goal"), ("objectives", "Objective"), ("strategy", "Strategy"), ("tactics", "Tactic"), ("innovation", "Innovation")]


def _structure_units(structure):
    """Items of a CGOSTI structure (goal, objectives, strategy, tactics) as comparable units."""
    units = []
    for key, label in STRUCTURE_LAYERS:
        value = (structure or {}).get(key)
        values = value if isinstance(value, list) else ([value] if value else [])
        for v in values:
            text = _norm_unit(v)
            if text:
                units.append({"text": f"{label}: {text}", "path": None, "section": key,
                              "pos": len(units), "layer": key, "value": text})
    return units


def _run_cgosti_compare(source_structure, subject_structure):
    """The CGOSTI comparison: the two structures compared item by item, layer by layer.
    Reworded items with the same meaning are a Match. Returns the audit plus one
    status per structure item so the page can colour the presentation."""
    src_units = _structure_units(source_structure)
    sub_units = _structure_units(subject_structure)
    if not src_units or not sub_units:
        return {"error": "Both CGOSTI structures need readable content."}

    plan = _deterministic_audit(src_units, sub_units, False)
    findings = list(plan["findings"])
    warnings, overview = [], ""
    if plan["needs_llm"]:
        judged = _judge_leftovers(plan["left_src"], plan["left_sub"], SYSTEM_PROMPT_AUDIT_CGOSTI)
        extra, judge_warnings, overview = _apply_judgement(*judged, allow_match=True)
        findings.extend(extra)
        warnings.extend(judge_warnings)
    try:
        cands = _lone_candidates(findings)
        _apply_lone(findings, _check_lone_items(cands, src_units, sub_units) if cands else {})
    except Exception:
        warnings.append("Could not check whether missing or drifted structure items repeat another item's meaning; they are reported as Missing or Drifted.")

    findings.sort(key=lambda f: f["_order"])
    where_src, where_sub = {}, {}
    for i, f in enumerate(findings):
        for u in f["_u_src"]:
            where_src[id(u)] = i
        for u in f["_u_sub"]:
            where_sub[id(u)] = i

    def items_for(units, where):
        out = []
        for u in units:
            i = where.get(id(u))
            f = findings[i] if i is not None else None
            out.append({"idx": u["pos"], "layer": u["layer"], "text": u["value"],
                        "status": f["status"] if f else None,
                        "also": list(f.get("also") or []) if f else [], "finding": i})
        return out

    items = {"source": items_for(src_units, where_src), "subject": items_for(sub_units, where_sub)}
    for f in findings:
        for private in ("_order", "_u_src", "_u_sub"):
            f.pop(private, None)

    audit = _finalise_audit({"findings": findings}, dedupe=False)
    audit["summary"] = _audit_summary(audit, len(src_units), len(sub_units), overview, "cgosti")
    audit["warnings"] = list(dict.fromkeys(audit.get("warnings", []) + warnings))
    if not audit["warnings"]:
        audit.pop("warnings")
    return {"audit": audit, "items": items}


def run_audit_compare(source, subject, include_structure=False, compare="text"):
    """
    Document audit. Two comparisons, each with its own verdict:

      "text"   — strict, word for word. Only identical text is a Match; any
                 difference is Changed, Missing, Drifted, Mixed or Duplicate.
      "cgosti" — the two documents are structured into CGOSTI and the structures
                 are compared layer by layer. Same meaning in different wording
                 is a Match. Every structure item carries a status for colouring.
      "both"   — both of the above.

    Returns a dict (not a formatted string) so the MCP tool (call_audit_compare)
    and the HTTP route can both format it.
    """
    if not ANTHROPIC_API_KEY:
        return {"error": "ANTHROPIC_API_KEY not configured on the MCP server."}
    compare = compare if compare in ("text", "cgosti", "both") else "text"
    do_text = compare in ("text", "both")
    do_cgosti = compare in ("cgosti", "both")
    if not (source or "").strip() or not (subject or "").strip():
        return {"error": "Both documents need readable content."}

    warnings = []
    plan, src_units, sub_units = None, [], []
    if do_text:
        src_units, src_mode, src_rep, src_note = _parse_units(source)
        sub_units, sub_mode, sub_rep, sub_note = _parse_units(subject)
        for label, note in (("baseline run", src_note), ("later run", sub_note)):
            if note:
                warnings.append(f"The {label} looks like JSON but is {note}.")
        if src_mode != sub_mode:
            # Only one side parsed as JSON: compare both as plain text so the formats line up.
            src_units, src_mode, src_rep, _ = _parse_units(source, force_text=True)
            sub_units, sub_mode, sub_rep, _ = _parse_units(subject, force_text=True)
            warnings.append("Both runs were compared as plain text because only one of them is valid JSON.")
        if not src_units or not sub_units:
            return {"error": "Both documents need readable content."}
        plan = _deterministic_audit(src_units, sub_units, src_mode == "json" and sub_mode == "json", src_rep, sub_rep)

    structure_info = {"built": bool(include_structure) or do_cgosti,
                      "reason": "requested" if include_structure else ("needed for the CGOSTI comparison" if do_cgosti else None)}

    judged = None
    source_structure = subject_structure = None
    structure_warnings = []
    extract_failure = None
    with ThreadPoolExecutor(max_workers=3) as executor:
        f_pair = f_src = f_sub = None
        if do_cgosti:
            f_pair = executor.submit(_safe_extract_pair, source, subject)
        elif include_structure:
            f_src = executor.submit(_safe_structure, source)
            f_sub = f_src if (source or "").strip() == (subject or "").strip() else executor.submit(_safe_structure, subject)
        f_llm = None
        if plan and plan["needs_llm"]:
            f_llm = executor.submit(_judge_leftovers, plan["left_src"], plan["left_sub"])
        f_lone = None
        if plan and not plan["needs_llm"]:
            early = _lone_candidates(plan["findings"])
            if early:
                f_lone = executor.submit(_check_lone_items, early, src_units, sub_units)
        if f_pair is not None:
            pair, extract_failure = f_pair.result()
            if pair:
                source_structure, subject_structure, w_ex = pair
                structure_warnings.extend(w_ex)
        elif f_src is not None:
            source_structure, w_src = f_src.result()
            subject_structure, w_sub = f_sub.result()
            structure_warnings.extend(w for w in (w_src, w_sub) if w)
        if f_llm is not None:
            try:
                judged = f_llm.result()
            except Exception:
                import traceback; traceback.print_exc()
                return {"error": "The differing items could not be compared (the response was cut off or invalid). Try again, or use shorter documents."}

    result = {"mode": compare, "structure": structure_info,
              "source_structure": source_structure, "subject_structure": subject_structure}

    if do_text:
        findings = list(plan["findings"])
        overview = ""
        if judged is not None:
            extra, judge_warnings, overview = _apply_judgement(*judged, allow_match=False)
            findings.extend(extra)
            warnings.extend(judge_warnings)

        # Extra look at lone Missing / Drifted items (Mixed or Duplicate inside their own document).
        try:
            if f_lone is not None:
                verdicts = f_lone.result()
            else:
                cands = _lone_candidates(findings)
                verdicts = _check_lone_items(cands, src_units, sub_units) if cands else {}
            _apply_lone(findings, verdicts)
        except Exception:
            warnings.append("Could not check whether missing or drifted items repeat another item's meaning; they are reported as Missing or Drifted.")

        findings.sort(key=lambda f: f["_order"])
        for f in findings:
            for private in ("_order", "_u_src", "_u_sub"):
                f.pop(private, None)

        audit = _finalise_audit({"findings": findings}, dedupe=False)
        audit["summary"] = _audit_summary(audit, len(src_units), len(sub_units), overview, "text")
        audit["warnings"] = list(dict.fromkeys(audit.get("warnings", []) + warnings))
        if not audit["warnings"]:
            audit.pop("warnings")
        result["audit"] = audit
    elif warnings:
        result["warnings"] = warnings

    if do_cgosti:
        if extract_failure:
            result["cgosti_error"] = extract_failure + " The text comparison is not affected."
        elif not (source_structure and subject_structure):
            result["cgosti_error"] = "The CGOSTI comparison could not read the CGOSTI layers of the documents."
        else:
            none_in = [name for name, st in (("Baseline run", source_structure), ("Later run", subject_structure)) if not st.get("present")]
            if none_in:
                result["cgosti_none"] = {"source": not source_structure.get("present"), "subject": not subject_structure.get("present")}
                result["cgosti_error"] = ("No CGOSTI was found in the " + " or the ".join(none_in)
                                          + ", so there is nothing to compare. A CGOSTI comparison needs at least one CGOSTI layer "
                                          "(Connecting, Goal, Objectives, Strategy, Tactics or Innovation) in each document.")
            else:
                try:
                    cg = _run_cgosti_compare(source_structure, subject_structure)
                    if "error" in cg:
                        result["cgosti_error"] = cg["error"]
                    else:
                        result["cgosti_audit"] = cg["audit"]
                        result["cgosti_items"] = cg["items"]
                        if structure_warnings:
                            cg["audit"]["warnings"] = list(dict.fromkeys(cg["audit"].get("warnings", []) + structure_warnings))
                        structure_warnings = []
                except Exception:
                    import traceback; traceback.print_exc()
                    result["cgosti_error"] = "The CGOSTI layers could not be compared (the response was cut off or invalid). Try again, or use shorter documents."

    if structure_warnings:
        result["warnings"] = list(dict.fromkeys(result.get("warnings", []) + structure_warnings))
    return result


def call_audit_compare(source, subject):
    """MCP-tool-style wrapper — returns a formatted text block, same pattern as call_transform etc."""
    try:
        result = run_audit_compare(source, subject)
        if "error" in result:
            return f"CGOSTI Document Audit error: {result['error']}"

        audit = result.get("audit", {})
        out = "CGOSTI DOCUMENT AUDIT REPORT\n"
        out += "Mighty Units Ltd · cgosti.mightyunits.com\n"
        out += "─" * 50 + "\n\n"
        out += f"VERDICT: {audit.get('verdict', 'Undetermined').upper()}\n\n"
        out += f"SUMMARY\n{audit.get('summary', '')}\n\n"
        out += (
            f"Match: {audit.get('match_count', 0)}  ·  Missing: {audit.get('missing_count', 0)}  ·  "
            f"Changed: {audit.get('changed_count', 0)}  ·  Mixed: {audit.get('mixed_count', 0)}  ·  "
            f"Drifted: {audit.get('drifted_count', 0)}  ·  Duplicate: {audit.get('duplicate_count', 0)}\n\n"
        )

        status_icon = {"match": "🟢", "missing": "🔴", "changed": "🟠",
                       "mixed": "🟡", "drifted": "⚪", "duplicate": "🟣"}
        for finding in audit.get("findings", []):
            icon = status_icon.get(finding.get("status"), "•")
            label = " + ".join([finding.get("status", "")] + list(finding.get("also") or [])).upper()
            out += f"{icon} [{finding.get('layer', '').upper()}] {label}\n"
            out += f"   Baseline: {finding.get('source_excerpt', '')}\n"
            out += f"   Later run: {finding.get('subject_excerpt', '')}\n"
            if finding.get("related_excerpt"):
                out += f"   First occurrence: {finding.get('related_excerpt')}\n"
            if finding.get("recommendation"):
                out += f"   Recommendation: {finding.get('recommendation')}\n"
            out += "\n"

        out += "─" * 50 + "\n"
        out += "CGOSTI FRAMEWORK © MIGHTY UNITS LTD 2026\n"
        out += "Powered by Claude (Anthropic)\n"
        return out

    except requests.exceptions.Timeout:
        return "CGOSTI Document Audit timed out. Please try again."
    except Exception as e:
        return f"CGOSTI Document Audit error: {str(e)}"


# ── Routes ──

@app.route("/", methods=["GET"])
def index():
    return jsonify({
        "name": "CGOSTI MCP Server",
        "vendor": "Mighty Units Ltd",
        "company_number": "16815780",
        "version": "1.0.0",
        "url": "https://mcp.mightyunits.com",
        "mcp_endpoint": "https://mcp.mightyunits.com/mcp",
        "tools": [t["name"] for t in TOOLS],
        "description": "Comprehensive structural memory for AI systems."
    })


@app.route("/policy-audit-demo", methods=["GET"])
def policy_audit_demo():
    """
    Serves the standalone Policy Audit System demo page. Internal use only —
    not part of the public CGOSTI Transformer. Reads the HTML file directly
    from the same directory as this app, so no template engine is needed.
    """
    try:
        demo_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "policy_audit_demo.html")
        with open(demo_path, "r", encoding="utf-8") as f:
            html = f.read()
        return html, 200, {"Content-Type": "text/html; charset=utf-8"}
    except FileNotFoundError:
        return jsonify({"error": "Demo page file not found on server."}), 404


@app.route("/compliance-check", methods=["GET"])
def compliance_check_demo():
    """
    Serves the standalone Northstar Facilities Ltd Compliance Check demo
    page — a SEPARATE page from policy-audit-demo, not a replacement.
    Calls /evaluate-compliance, which is deterministic date-arithmetic
    logic, not LLM structural comparison.
    """
    try:
        demo_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "compliance_check.html")
        with open(demo_path, "r", encoding="utf-8") as f:
            html = f.read()
        return html, 200, {"Content-Type": "text/html; charset=utf-8"}
    except FileNotFoundError:
        return jsonify({"error": "Compliance check page file not found on server."}), 404


@app.route("/northstar-audit-demo", methods=["GET"])
def northstar_audit_page():
    """
    Serves the third, separate demo page — Source policy + Subject worker
    record, with Claude generating the Subject's Goal/Objectives (cached
    for determinism) and the deterministic engine supplying the actual
    color verdicts. Does not replace policy-audit-demo or compliance-check.
    """
    try:
        demo_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "northstar_audit.html")
        with open(demo_path, "r", encoding="utf-8") as f:
            html = f.read()
        return html, 200, {"Content-Type": "text/html; charset=utf-8"}
    except FileNotFoundError:
        return jsonify({"error": "Northstar audit page file not found on server."}), 404


@app.route("/northstar-audit-demo2", methods=["GET"])
def northstar_audit_page_v2():
    """
    Fourth demo page (03/09/2026) — adds the Drift category, per
    Emmanuel's proposal: a Silver-coded, parallel signal for values that
    are not the exact words the policy defines for a field, even when
    correctly interpreted for compliance purposes. Drift never affects
    the verdict — it is surfaced separately in Goal/Objectives.
    Does NOT replace northstar-audit-demo.
    """
    try:
        demo_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "northstar_audit2.html")
        with open(demo_path, "r", encoding="utf-8") as f:
            html = f.read()
        return html, 200, {"Content-Type": "text/html; charset=utf-8"}
    except FileNotFoundError:
        return jsonify({"error": "Northstar audit v2 page file not found on server."}), 404


@app.route("/adversarial-checklist", methods=["GET"])
def adversarial_checklist_page():
    """
    Fifth demo page (17/09/2026) — the CGOSTI Adversarial Checklist Tool,
    built from Garry Cameron's (Subsurface) delivered pressure-by-layer
    matrix. Separate from all Northstar pages; a genuinely different
    assessment domain, not a compliance verdict.
    """
    try:
        demo_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "adversarial_checklist.html")
        with open(demo_path, "r", encoding="utf-8") as f:
            html = f.read()
        return html, 200, {"Content-Type": "text/html; charset=utf-8"}
    except FileNotFoundError:
        return jsonify({"error": "Adversarial checklist page file not found on server."}), 404


@app.route("/grc", methods=["GET"])
def grc_page():
    """
    Sixth demo page (03/10/2026) — the CGOSTI GRC System: a generic
    governance/risk/compliance tool accepting ANY user's rulebook, with
    dynamic verdict vocabulary (not fixed to Northstar's or any other
    specific client's labels). Two modes: CGO (Simple, Goal+Objectives,
    Emmanuel's method generalised) and CGOSTI (Complex, five-layer,
    Garry's method generalised). LLM-driven, not deterministic.
    """
    try:
        demo_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "grc_system.html")
        with open(demo_path, "r", encoding="utf-8") as f:
            html = f.read()
        return html, 200, {"Content-Type": "text/html; charset=utf-8"}
    except FileNotFoundError:
        return jsonify({"error": "GRC system page file not found on server."}), 404


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "ok", "service": "CGOSTI MCP Server"})


@app.route("/mcp", methods=["GET"])
def mcp_info():
    return jsonify({**MCP_SERVER_INFO, "tools": TOOLS})


@app.route("/mcp", methods=["POST"])
def mcp_handler():
    body = request.get_json()
    if not body:
        return jsonify({"error": "Invalid JSON"}), 400

    method = body.get("method", "")
    params = body.get("params", {})
    req_id = body.get("id")

    def ok(result):
        return jsonify({"jsonrpc": "2.0", "id": req_id, "result": result})

    def err(code, message):
        return jsonify({
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": code, "message": message}
        })

    if method == "initialize":
        return ok(MCP_SERVER_INFO)

    elif method == "tools/list":
        return ok({"tools": TOOLS})

    elif method == "tools/call":
        tool_name = params.get("name")
        args = params.get("arguments", {})

        if tool_name == "cgosti_audit_compare":
            source_doc = args.get("source", "")
            subject_doc = args.get("subject", "")
            if not source_doc or not subject_doc:
                return err(-32602, "Both 'source' and 'subject' are required")
            result = call_audit_compare(source_doc, subject_doc)
            return ok({
                "content": [{"type": "text", "text": result}],
                "isError": False
            })

        subject = args.get("subject", "")
        if not subject:
            return err(-32602, "subject is required")

        if tool_name == "cgosti_transform":
            result = call_transform(subject, args.get("layers"))
        elif tool_name == "cgosti_connect":
            result = call_connect(subject)
        elif tool_name == "cgosti_health":
            result = call_health(subject)
        else:
            return err(-32601, f"Tool not found: {tool_name}")

        return ok({
            "content": [{"type": "text", "text": result}],
            "isError": False
        })

    elif method == "notifications/initialized":
        return ok({})

    else:
        return err(-32601, f"Method not found: {method}")


_STATUS_CLASSIFICATION_CACHE = {}

DIRECT_YES_VALUES = {"valid", "current", "complete", "done", "not_required", "not required", "active"}
DIRECT_NO_VALUES = {"missing", "incomplete", "not completed", "not_complete", "absent", "expired", "none"}
KNOWN_AMBIGUOUS_VALUES = {"not provided", "not_provided", "postpone", "postponed", "pending",
                           "n/a", "na", "unavailable", "not available", "unknown", "tbc", "tbd"}


def classify_status_answer(status_text):
    """
    REBUILT (03/09/2026, per Emmanuel's direct feedback in our meeting):
    the previous synonym-based Drift ("incomplete" flagged as Drift just
    for not being the exact word "missing") was REJECTED. Emmanuel was
    explicit that a synonym which directly and unambiguously answers the
    rule's yes/no question is NOT drift — it resolves normally to
    Compliant or Non-Compliant, same as the exact word would.

    The real distinction is whether a value DIRECTLY ANSWERS the rule's
    question at all, or is EVASIVE/NON-COMMITTAL about the underlying
    fact. "Incomplete" and "not completed" both directly say NO — the
    requirement was not met. "Not provided" does not say yes or no — it
    only says information is absent, which is a fundamentally different
    kind of answer: an unanswerable/ambiguous one, not a negative one.

    Returns "yes", "no", "ambiguous", or "unknown" (needs LLM for
    genuinely novel wording not covered by any of the three known sets).
    """
    if not isinstance(status_text, str) or not status_text.strip():
        return "no"  # empty/None genuinely means missing — a direct, unambiguous "no"

    key = status_text.strip().lower()
    if key in DIRECT_YES_VALUES:
        return "yes"
    if key in DIRECT_NO_VALUES:
        return "no"
    if key in KNOWN_AMBIGUOUS_VALUES:
        return "ambiguous"

    if key in _STATUS_CLASSIFICATION_CACHE:
        return _STATUS_CLASSIFICATION_CACHE[key]

    if not ANTHROPIC_API_KEY:
        return "unknown"

    try:
        client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
        msg = client.messages.create(
            model="claude-sonnet-5-5", max_tokens=4096,
            system=[{"type": "text", "text":
                "You classify a single compliance status word or phrase into exactly one category. "
                "Reply with ONLY one word: YES, NO, or AMBIGUOUS — nothing else, no punctuation, no explanation. "
                "YES means the value directly and unambiguously confirms the requirement is satisfied "
                "(e.g. complete, valid, current, done). "
                "NO means the value directly and unambiguously confirms the requirement is NOT satisfied "
                "(e.g. missing, incomplete, not completed, expired, absent). "
                "AMBIGUOUS means the value does not directly answer whether the requirement is satisfied or "
                "not — it only indicates that information is unavailable, deferred, or unclear "
                "(e.g. not provided, postponed, pending, TBC, unknown)."}],
            messages=[{"role": "user", "content": f'Status: "{status_text}"'}]
        )
        answer = _msg_text(msg).strip().upper()
        if answer == "YES":
            result = "yes"
        elif answer == "NO":
            result = "no"
        elif answer == "AMBIGUOUS":
            result = "ambiguous"
        else:
            result = "unknown"  # model didn't answer cleanly - don't guess
    except Exception:
        result = "unknown"  # fail safe: API error means we genuinely don't know

    _STATUS_CLASSIFICATION_CACHE[key] = result
    return result


def evaluate_worker_compliance(record, today=None):
    """
    Deterministic Northstar Facilities Ltd compliance evaluation — pure
    date arithmetic and rule checks, NOT LLM judgement. Implements the
    full Rules 1-11 of the Field Worker Compliance Standard, per
    Emmanuel Amadi's confirmed corrections (27/08/2026):

      - Worker Assignment / Site Context is now its own explicit finding,
        since DBS and Site Induction both depend on it.
      - Rule 11 (Data-Quality Exception) is implemented: when a field's
        status explicitly says "valid"/"complete" but its expiry date has
        already passed, that is a genuine internal contradiction — it is
        NOT silently resolved into non_compliant (Rule 8). It is flagged
        for human review instead.

    Returns one of five states: compliant, non_compliant, expiring_soon,
    assignment_specific_non_compliant, data_quality_exception — plus the
    specific findings (with Reason / Required Action per finding) and the
    Overall Status / Triggering Requirement(s), matching the two-section
    report format (Worker Compliance Evaluation / Evaluation Controls
    Applied) agreed with Emmanuel.
    """
    if today is None:
        today = date.today()

    req = record.get("requirements", {})
    worker = record.get("worker", {})
    findings = []

    mandatory_fields = [
        "right_to_work", "identity_verification", "health_and_safety_training",
        "role_certification", "site_induction"
    ]

    state_priority = {"compliant": 0, "expiring_soon": 1, "assignment_specific_non_compliant": 2,
                       "non_compliant": 3, "data_quality_exception": 4}
    worst_state = "compliant"

    def upgrade(new_state):
        nonlocal worst_state
        if state_priority[new_state] > state_priority[worst_state]:
            worst_state = new_state

    # Worker Assignment / Site Context — explicit per Emmanuel's correction,
    # since DBS and Site Induction both depend on this context.
    findings.append({
        "field": "worker_assignment_site_context", "status": worker.get("site"), "verdict": "compliant",
        "detail": f"Worker assigned to {worker.get('site')} — {'Sensitive Site' if worker.get('sensitive_site') else 'Standard Site'}.",
        "required_action": None
    })

    NOT_REQUIRED_EQUIVALENTS = {"not_required", "not required", "n/a", "na", "not applicable", "exempt", "optional"}
    drift_log = []  # INTERNAL ONLY — every Data-Quality Exception event, logged for Mighty Units' own
                     # visibility. Per Emmanuel's explicit instruction (03/09/2026 meeting): this must
                     # NEVER appear in the Verdict report/export Trustera receives.

    for field in mandatory_fields:
        item = req.get(field, {})
        status = item.get("status")
        expiry_str = item.get("expiry_date")

        # RULE 11 (field-level): unconditionally mandatory field asserting "not required"
        if isinstance(status, str) and status.strip().lower() in NOT_REQUIRED_EQUIVALENTS:
            detail = f"{field.replace('_', ' ').title()} is marked '{status}', but this requirement is unconditionally mandatory under the Compliance Standard — there is no scenario in which it is not required. This contradicts the policy itself."
            findings.append({"field": field, "status": status, "verdict": "data_quality_exception",
                              "detail": detail,
                              "required_action": "Flag for human review — this status value is not valid for a field the policy makes unconditionally mandatory."})
            drift_log.append({"field": field, "raw_value": status, "reason": "field_level_contradiction", "detail": detail})
            upgrade("data_quality_exception")
            continue

        # REBUILT (03/09/2026, per Emmanuel's direct meeting feedback): three-way
        # classification (yes/no/ambiguous), NOT the old two-way present/missing.
        # A synonym that directly answers yes or no (e.g. "incomplete" = a direct
        # NO) resolves NORMALLY to Compliant/Non-Compliant — it is NOT drift.
        # Only a value that fails to directly answer the question at all (e.g.
        # "not provided") becomes a Data-Quality Exception.
        answer = classify_status_answer(status)

        if answer == "no":
            findings.append({"field": field, "status": status, "verdict": "non_compliant",
                              "detail": f"{field.replace('_', ' ').title()} evidence is missing or not completed.",
                              "required_action": f"Obtain and submit {field.replace('_', ' ')} evidence."})
            upgrade("non_compliant")
            continue

        if answer in ("ambiguous", "unknown"):
            reason = "ambiguous_value" if answer == "ambiguous" else "unclassifiable_value"
            detail = (f"{field.replace('_', ' ').title()} has a value ('{status}') that does not directly "
                      f"confirm whether the requirement is satisfied or not — it indicates information is "
                      f"unavailable, deferred, or unclear, rather than answering the requirement directly. "
                      f"The Compliance Standard requires {field.replace('_', ' ')} evidence to be positively "
                      f"provided; this value neither confirms nor denies that.")
            findings.append({"field": field, "status": status, "verdict": "data_quality_exception",
                              "detail": detail,
                              "required_action": "Flag for human review — this value does not directly answer the requirement."})
            drift_log.append({"field": field, "raw_value": status, "reason": reason, "detail": detail})
            upgrade("data_quality_exception")
            continue

        # answer == "yes" from here on — proceed to expiry-date logic as before
        if expiry_str:
            try:
                expiry = date.fromisoformat(expiry_str)
                days_left = (expiry - today).days
            except ValueError:
                findings.append({"field": field, "status": status, "verdict": "data_quality_exception",
                                  "detail": f"{field.replace('_', ' ').title()} has an unparseable expiry date: {expiry_str}",
                                  "required_action": "Flag for human review — expiry date could not be parsed."})
                upgrade("data_quality_exception")
                continue

            # RULE 11: status explicitly says "valid"/"complete" but the date fact
            # says it already expired — a genuine internal contradiction, not an
            # ordinary expiry (Rule 8). Must be flagged for review, not auto-resolved.
            if days_left < 0 and status in ("valid", "complete"):
                findings.append({"field": field, "status": status, "expiry_date": expiry_str, "verdict": "data_quality_exception",
                                  "detail": f"{field.replace('_', ' ').title()} is marked '{status}' but its expiry date ({expiry_str}) has already passed {abs(days_left)} day(s) ago — contradictory record.",
                                  "required_action": "Flag for human review — do not treat as automatically compliant or non-compliant."})
                upgrade("data_quality_exception")
            elif days_left < 0:
                findings.append({"field": field, "status": status, "expiry_date": expiry_str, "verdict": "non_compliant",
                                  "detail": f"{field.replace('_', ' ').title()} expired {abs(days_left)} day(s) ago ({expiry_str}).",
                                  "required_action": f"Renew {field.replace('_', ' ')} immediately — overdue."})
                upgrade("non_compliant")
            elif days_left <= 30:
                findings.append({"field": field, "status": status, "expiry_date": expiry_str, "verdict": "expiring_soon",
                                  "detail": f"{field.replace('_', ' ').title()} expires in {days_left} day(s) ({expiry_str}) — within the 30-day action window.",
                                  "required_action": f"Renew {field.replace('_', ' ')} before {expiry_str}."})
                upgrade("expiring_soon")
            else:
                findings.append({"field": field, "status": status, "expiry_date": expiry_str, "verdict": "compliant",
                                  "detail": f"{field.replace('_', ' ').title()} is valid, {days_left} day(s) remaining.",
                                  "required_action": None})
        else:
            findings.append({"field": field, "status": status, "verdict": "compliant",
                              "detail": f"{field.replace('_', ' ').title()} status: {status}.",
                              "required_action": None})

    dbs = req.get("dbs_check", {})
    dbs_status = dbs.get("status")

    # CASCADE (per Emmanuel's exact example, 03/09/2026 meeting): if Site
    # Induction's status is ambiguous, deployment to this specific site was
    # never confirmed — which means DBS's stated value (dependent on the
    # worker genuinely being assigned/deployed here) cannot be verified
    # either, regardless of what DBS itself says.
    #
    # FIXED (per direct testing feedback): the cascade must ONLY apply when
    # the worker is at a Sensitive Site. At a Standard Site, "DBS not
    # required" is independently true based on worker.sensitive_site alone
    # — a fact that does NOT depend on whether Site Induction has been
    # confirmed. Cascading here would incorrectly flag a second, unrelated
    # Data-Quality Exception for a value that was never actually in doubt.
    site_induction_finding = next((f for f in findings if f["field"] == "site_induction"), None)
    site_induction_is_ambiguous = site_induction_finding and site_induction_finding["verdict"] == "data_quality_exception"
    dbs_genuinely_depends_on_deployment = worker.get("sensitive_site") is True

    if site_induction_is_ambiguous and dbs_genuinely_depends_on_deployment:
        detail = ("DBS Check's stated value cannot be independently verified: Site Induction's own status is "
                   "unresolved (Data-Quality Exception), which means deployment to this Sensitive Site was "
                   "never confirmed. DBS relevance and status depend on genuine site deployment, so this "
                   "finding is unverifiable until Site Induction is resolved.")
        findings.append({"field": "dbs_check", "status": dbs_status, "verdict": "data_quality_exception",
                          "detail": detail,
                          "required_action": "Resolve the Site Induction Data-Quality Exception first — DBS cannot be independently verified until then."})
        drift_log.append({"field": "dbs_check", "raw_value": dbs_status, "reason": "cascade_from_site_induction", "detail": detail})
        upgrade("data_quality_exception")
    elif worker.get("sensitive_site"):
        if dbs_status not in ("valid", "complete"):
            findings.append({"field": "dbs_check", "status": dbs_status, "verdict": "assignment_specific_non_compliant",
                              "detail": "DBS Check is mandatory at a Sensitive Site and is missing or not valid.",
                              "required_action": "Obtain a valid DBS Check before deployment to a Sensitive Site."})
            upgrade("assignment_specific_non_compliant")
        else:
            findings.append({"field": "dbs_check", "status": dbs_status, "verdict": "compliant",
                              "detail": "DBS Check is valid, as required for this Sensitive Site assignment.",
                              "required_action": None})
    else:
        findings.append({"field": "dbs_check", "status": dbs_status, "verdict": "compliant",
                          "detail": "DBS Check not required — worker is not assigned to a Sensitive Site.",
                          "required_action": None})

    triggering = [f["field"] for f in findings if f["verdict"] == worst_state and f["field"] != "worker_assignment_site_context"]

    # Evaluation Controls Applied — Section B of the two-section report format.
    controls_applied = [
        "Expiry monitoring applied (30-day window, Rule 9)",
        "Data-quality validation applied (status/date contradiction check, Rule 11)",
        "Assignment-specific rules applied (Rule 10)" if worker.get("sensitive_site") else "Assignment-specific rules not applicable (Standard Site)",
        "Sensitive-site rule evaluated" if worker.get("sensitive_site") else "Sensitive-site rule not applicable",
        "Overall compliance status calculated",
    ]

    return {
        "worker_name": worker.get("name"),
        "poc_case_id": record.get("poc_case_id"),
        "overall_status": worst_state,
        "verdict": worst_state,  # backward-compat key for compliance_check.html and northstar_audit.html
        "triggering_requirements": triggering,
        "controls_applied": controls_applied,
        "drift_log": drift_log,  # INTERNAL ONLY — every Data-Quality Exception event. Never include in the customer-facing Verdict report/export.
        "evaluation_date": today.isoformat(),
        "findings": findings,
    }



# ---------------------------------------------------------------------------
# CGOSTI GRC helpers: evaluation date, test-metadata stripping, consistency
# ---------------------------------------------------------------------------
_ISO_DATE_RE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")


def _is_test_metadata_key(key):
    """True for demo/QA answer-key fields (e.g. expected_outcome_for_controller_only).
    Token-based on purpose, so legitimate fields such as expected_delivery_date or
    information_for_demographics are NOT treated as test metadata."""
    toks = [t for t in re.split(r"[^a-z0-9]+", str(key).lower()) if t]

    def has(*seq):
        n = len(seq)
        return any(tuple(toks[i:i + n]) == seq for i in range(len(toks) - n + 1))

    if toks[:2] in (["expected", "outcome"], ["expected", "verdict"], ["expected", "result"]):
        return True
    return (has("controller", "only") or has("demo", "only") or has("for", "demo")
            or has("answer", "key") or has("test", "note") or has("test", "notes"))


def _strip_test_metadata(subject_text):
    """If the Subject is JSON, remove answer-key fields before the model sees it.
    Returns (cleaned_text, removed_field_names). Non-JSON subjects pass through
    unchanged (the prompt tells the model to ignore such fields)."""
    removed = []
    try:
        data = json.loads(subject_text)
    except (ValueError, TypeError):
        return subject_text, removed

    def clean(node):
        if isinstance(node, dict):
            out = {}
            for k, v in node.items():
                if _is_test_metadata_key(k):
                    removed.append(k)
                    continue
                out[k] = clean(v)
            return out
        if isinstance(node, list):
            return [clean(i) for i in node]
        return node

    cleaned = clean(data)
    if not removed:
        return subject_text, removed
    return json.dumps(cleaned, indent=2, ensure_ascii=False), removed


def _build_date_reference(text, eval_date):
    """Server-side date arithmetic: for every YYYY-MM-DD date in the Subject, the
    exact calendar-day difference from the evaluation date."""
    seen = {}
    for m in _ISO_DATE_RE.finditer(text):
        raw = m.group(0)
        if raw in seen:
            continue
        try:
            d = datetime.strptime(raw, "%Y-%m-%d").date()
        except ValueError:
            continue
        seen[raw] = (d - eval_date).days
    if not seen:
        return "(no YYYY-MM-DD dates found in the Subject)"
    lines = []
    for raw, delta in sorted(seen.items()):
        if delta < 0:
            rel = f"{-delta} days in the past"
        elif delta == 0:
            rel = "today"
        else:
            rel = f"{delta} days in the future"
        lines.append(f"- {raw}: {rel} (difference {delta:+d} days from the evaluation date)")
    return "\n".join(lines)


def _date_deltas(text, eval_date):
    """{iso_date: calendar-day difference from eval_date} for every valid YYYY-MM-DD date in text."""
    out = {}
    for m in _ISO_DATE_RE.finditer(text):
        raw = m.group(0)
        if raw in out:
            continue
        try:
            out[raw] = (datetime.strptime(raw, "%Y-%m-%d").date() - eval_date).days
        except ValueError:
            continue
    return out


def _grc_prepare_inputs(body):
    """Shared input handling for both GRC routes. Returns (ctx, None) or (None, error_response)."""
    rulebook = (body.get("rulebook") or "").strip()
    subject = (body.get("subject") or "").strip()
    if not rulebook or not subject:
        return None, (jsonify({"error": "Both 'rulebook' and 'subject' are required."}), 400)
    raw_date = str(body.get("evaluation_date") or "").strip()
    if raw_date:
        try:
            eval_date = datetime.strptime(raw_date, "%Y-%m-%d").date()
        except ValueError:
            return None, (jsonify({"error": "'evaluation_date' must be a valid date in YYYY-MM-DD format."}), 400)
    else:
        eval_date = datetime.now(timezone.utc).date()
    subject_clean, removed = _strip_test_metadata(subject)
    return {
        "rulebook": rulebook,
        "subject": subject_clean,
        "removed": removed,
        "eval_date": eval_date,
        "date_table": _build_date_reference(subject_clean, eval_date),
        "date_deltas": _date_deltas(subject_clean, eval_date),
    }, None


def _grc_user_message(ctx, extra=""):
    return (
        f"EVALUATION DATE (today for this assessment): {ctx['eval_date'].isoformat()}\n\n"
        f"DATE REFERENCE TABLE (computed by the server, relative to the evaluation date):\n{ctx['date_table']}\n\n"
        f"RULEBOOK:\n{ctx['rulebook']}\n\nSUBJECT:\n{ctx['subject']}{extra}"
    )


def _grc_model_call(system_prompt, messages, max_tokens):
    client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
    msg = client.messages.create(
        model="claude-sonnet-5-5", max_tokens=max_tokens,
        system=[{"type": "text", "text": system_prompt, "cache_control": {"type": "ephemeral"}}],
        messages=messages,
    )
    raw = _msg_text(msg).replace("```json", "").replace("```", "").strip()
    parsed = json.loads(raw)
    if not isinstance(parsed, dict):
        raise ValueError("The assessment did not return a JSON object.")
    return raw, parsed


def _grc_cache_get(key):
    blob = _STRUCTURE_CACHE.get(key)
    if blob is None:
        return None
    return json.loads(_fernet.decrypt(blob).decode("utf-8"))


def _grc_cache_put(key, result):
    _STRUCTURE_CACHE[key] = _fernet.encrypt(json.dumps(result).encode("utf-8"))


def _norm_label(s):
    return re.sub(r"[\s_\-]+", " ", str(s or "").strip().lower())


_SELF_CORRECTION_RE = re.compile(
    r"\b(?:re-?evaluat(?:e|ing)\b|reconsider(?:ing)?\b|on second thought\b|on reflection\b|upon reflection\b)"
    r"|\b(?:wait|hmm+|oops|hold on)(?:\s*[,.:;!…—–]|\s+-\s)"
    r"|\bactually,|\bcorrection:|\blet me (?:re|check|recalculate|reconsider)", re.I)
_LEGAL_TERMS_RE = re.compile(
    r"\b(?:un)?lawful(?:ly)?\b|\billegal(?:ly)?\b|\blegally\b|\bcriminal(?:ly)?\b|\bby law\b|\bbreach of (?:the )?law\b|\bcontravene[sd]?\b", re.I)
_CLASSIFYING_VERBS = r"(?:constitutes|amounts to|classified as|classed as|falls under|treated as)"
_DAY_CLAIM_PATTERNS = [
    (re.compile(r"(\d+)\s+(?:calendar\s+)?days?\s+in\s+the\s+(future|past)\b", re.I), None),
    (re.compile(r"(\d+)\s+(?:calendar\s+)?days?\s+(?:away|remaining|ahead)\b", re.I), "future"),
    (re.compile(r"(\d+)\s+(?:calendar\s+)?days?\s+(?:ago|overdue)\b", re.I), "past"),
    (re.compile(r"(?<![\w.])([+\-−–])(\d+)\s+days?\b"), "signed"),
]


def _day_claims(text):
    """[(n, is_past)] for every explicit 'N days in the future/past', 'N days away/ago' or '+N/-N days' statement."""
    claims = []
    for rx, kind in _DAY_CLAIM_PATTERNS:
        for m in rx.finditer(text or ""):
            if kind is None:
                claims.append((int(m.group(1)), m.group(2).lower() == "past"))
            elif kind == "signed":
                claims.append((int(m.group(2)), m.group(1) in "-−–"))
            else:
                claims.append((int(m.group(1)), kind == "past"))
    return claims


def _legal_stem(term):
    return re.sub(r"^un", "", re.sub(r"ly$", "", term))


_DEPLOY_RE = re.compile(r"\bdeploy\w*", re.I)
_DEPLOY_DIRECTIVE_RES = [re.compile(x, re.I) for x in (
    # "must not be deployed", "should not be deployed", "cannot lawfully be deployed", "never deployed"
    r"\b(?:must|should|shall|cannot|can not|can't|may not|never)\s+(?:\w+\s+){0,3}?deploy\w*",
    # "do not deploy", "not to be deployed", "not be deployed"
    r"\bnot\s+(?:to\s+)?(?:be\s+)?deploy\w*",
    # "deployment ... must not proceed"
    r"\bdeploy\w*(?:\s+\w+){0,6}?\s+(?:must|should|shall|cannot|can not|can't)\s+(?:not\s+)?(?:proceed|go ahead|continue|happen|take place|be (?:allowed|permitted|confirmed|approved))",
    # "before deployment", "before X is deployed", "until ... deployed", "unless ... deployed"
    r"\b(?:before|prior to|until|unless)\b[^.;]{0,80}?\bdeploy\w*",
    r"\bdeploy\w*[^.;]{0,40}?\b(?:until|unless|only after|only once)\b",
    # "barred from deployment", "not eligible for deployment", "prohibited"
    r"\b(?:not\s+(?:eligible|permitted|allowed|approved|cleared)|ineligible|barred|prohibited)\b[^.;]{0,40}?\bdeploy\w*",
    r"\bdeploy\w*[^.;]{0,40}?\b(?:prohibited|barred|not permitted|not allowed)\b",
)]


def _deploy_directive_sentences(text):
    """Sentences that state a deployment restriction or precondition (e.g. 'must not be
    deployed', 'before deployment', 'barred from deployment'). Purely descriptive uses
    ('not required for this deployment', 'assigned to a deployment at Site A') are not
    directives."""
    return [sent.strip() for sent in re.split(r"(?<=[.!?;])\s+", str(text or ""))
            if any(rx.search(sent) for rx in _DEPLOY_DIRECTIVE_RES)]


def _rulebook_deploy_markers(rulebook):
    """(normalised requirement names, rule numbers) of rulebook lines that themselves mention deployment."""
    names, numbers = set(), set()
    for line in str(rulebook or "").splitlines():
        if not _DEPLOY_RE.search(line):
            continue
        body = line.strip()
        m = re.match(r"(?:rule|requirement)?\s*(\d+)[.)]\s*(.*)", body, re.I)
        if m:
            numbers.add(m.group(1))
            body = m.group(2)
        name = _norm_label(re.split(r"[:—–]|\s-\s", body, maxsplit=1)[0])
        if len(name) >= 4:
            names.add(name)
    return names, numbers


def _deploy_grounded(context, names, numbers):
    """True if the context (a finding's requirement text, or a summary sentence) refers to a rulebook line that mentions deployment."""
    c = _norm_label(context)
    if any(n in c for n in names):
        return True
    return any(re.search(r"\b(?:rule|requirement)\s+" + n + r"\b", c) for n in numbers)


def _grc_cgo_consistency_issues(result, rulebook=None, date_deltas=None):
    """Detects the 'two verdicts in one response' failure and its close relatives:
    overall verdict vs the rulebook's labels / triggering requirements / summary;
    each finding's verdict vs its own reason (incl. self-correction leaking into text);
    the derivation/summary classifying the case as a different label than the verdict;
    and legal wording the rulebook itself does not use."""
    issues = []
    labels = {_norm_label(l) for l in (result.get("verdict_labels_found") or []) if l}
    overall = _norm_label(result.get("overall_verdict"))
    if not overall:
        return ["overall_verdict is missing."]
    if labels and overall not in labels:
        issues.append(f"overall_verdict '{result.get('overall_verdict')}' is not one of the Rulebook's verdict labels found ({', '.join(sorted(labels))}).")

    findings = [f for f in (result.get("findings") or []) if isinstance(f, dict)]
    by_req = {_norm_label(f.get("requirement")): f for f in findings}
    for t in (result.get("triggering_requirements") or []):
        tn = _norm_label(t)
        match = by_req.get(tn)
        if match is None:
            for k, f in by_req.items():
                if k and tn and (k in tn or tn in k):
                    match = f
                    break
        if match is None:
            continue
        fv = _norm_label(match.get("verdict"))
        if labels and fv in labels and overall in labels and fv != overall:
            issues.append(f"triggering requirement '{t}' has verdict '{match.get('verdict')}' but overall_verdict is '{result.get('overall_verdict')}'.")

    summary = _norm_label(result.get("summary"))
    if summary and overall not in summary:
        others = [l for l in labels if l != overall and l in summary]
        if others:
            issues.append(f"the summary refers to '{others[0]}' but does not state the overall verdict '{result.get('overall_verdict')}'.")

    # each finding: verdict field vs its own explanation
    for f in findings:
        req = " ".join(str(f.get("requirement") or "").split())
        fv = _norm_label(f.get("verdict"))
        raw_text = " ".join(str(f.get(k) or "") for k in ("evidence", "reason"))
        if _SELF_CORRECTION_RE.search(raw_text):
            issues.append(f"finding '{req}' contains a self-correction in its text; a verdict field must be a single final decision.")
        text = _norm_label(raw_text)
        for L in sorted(labels, key=len, reverse=True):
            if L != fv and re.search(r"\bverdict(?:\s+is|\s+should\s+be|\s+remains|\s+is\s+therefore|\s+therefore\s+is|:)\s+(?:(?:a|an|the)\s+)?" + re.escape(L) + r"\b", text):
                issues.append(f"finding '{req}' has verdict '{f.get('verdict')}' but its own reason concludes '{L}'.")
                break

    # derivation / summary classifying the case as a different (more specific) label than the verdict
    classif = _norm_label(" ".join([str(result.get("summary") or ""), str(result.get("verdict_derivation") or "")]))
    for L in sorted(labels, key=len, reverse=True):
        if L != overall and re.search(r"\b" + _CLASSIFYING_VERBS + r"\s+(?:(?:a|an|the)\s+)?" + re.escape(L) + r"\b", classif):
            issues.append(f"the reasoning classifies the case as '{L}' but overall_verdict is '{result.get('overall_verdict')}'; use the most specific applicable label.")
            break

    # legal wording the rulebook does not use
    if rulebook is not None:
        rb = _norm_label(rulebook)
        out_text = " ".join([str(result.get("summary") or ""), str(result.get("verdict_derivation") or "")]
                            + [str(f.get(k) or "") for f in findings for k in ("evidence", "reason", "required_action")])
        used = []
        for m in _LEGAL_TERMS_RE.finditer(out_text):
            term = m.group(0).lower()
            if term not in used and _legal_stem(_norm_label(term)) not in rb:
                used.append(term)
        if used:
            issues.append("the output uses legal wording the Rulebook does not use (" + ", ".join(used) + "); conclusions must stay within the Rulebook's own terms.")

    # deployment restrictions the rulebook does not state
    if rulebook is not None:
        d_names, d_numbers = _rulebook_deploy_markers(rulebook)
        has_deploy_rule = bool(d_names or d_numbers)
        def snip(t):
            m = _DEPLOY_RE.search(t)
            a, b = max(0, m.start() - 60), min(len(t), m.end() + 50)
            return ("…" if a else "") + t[a:b] + ("…" if b < len(t) else "")
        for f in findings:
            req = " ".join(str(f.get("requirement") or "").split())
            if has_deploy_rule and _deploy_grounded(req, d_names, d_numbers):
                continue
            hits = _deploy_directive_sentences(" ".join(str(f.get(k) or "") for k in ("evidence", "reason", "required_action")))
            if hits:
                issues.append(f"finding '{req}' states a deployment restriction (\"{snip(hits[0])}\") that the Rulebook does not state for this requirement; describe the consequence in the Rulebook's own terms.")
        for sent in _deploy_directive_sentences(" ".join([str(result.get("summary") or ""), str(result.get("verdict_derivation") or "")])):
            if has_deploy_rule and _deploy_grounded(sent, d_names, d_numbers):
                continue
            issues.append(f"the summary/derivation states a deployment restriction (\"{snip(sent)}\") that the Rulebook does not state; describe the consequence in the Rulebook's own terms.")
            break

    # day-count claims vs the server's own date arithmetic
    if date_deltas:
        rb_nums = {int(n) for n in re.findall(r"(\d+)[\s-]*(?:(?:calendar|working|business)[\s-]+)?days?\b", str(rulebook or ""), re.I)}
        pairs_all = {(abs(v), v < 0) for v in date_deltas.values()}

        def fmt(iso, v):
            return f"{iso} is {abs(v)} days in the {'past' if v < 0 else 'future'}" if v else f"{iso} is today"

        for f in findings:
            req = " ".join(str(f.get("requirement") or "").split())
            text = " ".join(str(f.get(k) or "") for k in ("evidence", "reason"))
            cited = {m.group(0): date_deltas[m.group(0)] for m in _ISO_DATE_RE.finditer(text) if m.group(0) in date_deltas}
            if not cited:
                continue
            ok_pairs = {(abs(v), v < 0) for v in cited.values()}
            for n, is_past in _day_claims(text):
                if n in rb_nums or (n, is_past) in ok_pairs:
                    continue
                issues.append(f"finding '{req}' states {n} days in the {'past' if is_past else 'future'}, but the date(s) it cites are: "
                              + "; ".join(fmt(i, v) for i, v in cited.items()) + ". Use the figures from the DATE REFERENCE TABLE.")
                break
        loose = " ".join([str(result.get("summary") or ""), str(result.get("verdict_derivation") or "")])
        for n, is_past in _day_claims(loose):
            if n in rb_nums or (n, is_past) in pairs_all:
                continue
            issues.append(f"the summary/derivation states {n} days in the {'past' if is_past else 'future'}, but no date in the Subject is {n} days "
                          f"{'in the past' if is_past else 'in the future'} from the evaluation date.")
            break
    return issues


def _grc_options_response():
    resp = jsonify({"status": "ok"})
    req_origin = request.headers.get("Origin", "")
    resp.headers["Access-Control-Allow-Origin"] = req_origin if req_origin in ALLOWED_ORIGINS else ALLOWED_ORIGINS[0]
    resp.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    resp.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
    resp.headers["Access-Control-Max-Age"] = "3600"
    return resp, 200


@app.route("/grc-cgo", methods=["POST", "OPTIONS"])
def grc_cgo_http():
    """
    CGOSTI GRC — Simple (CGO) mode: Goal + Objectives only, single verdict,
    using the Rulebook's own dynamic verdict vocabulary. LLM-driven, not
    deterministic. Reliability measures: temperature=0; explicit evaluation
    date and server-computed date arithmetic; answer-key fields stripped from
    the Subject; server-side consistency check with one corrective retry and a
    visible warning (never a silent contradiction) if it still fails.
    """
    if request.method == "OPTIONS":
        return _grc_options_response()

    body = request.get_json()
    if not body:
        return jsonify({"error": "Invalid JSON"}), 400
    ctx, err = _grc_prepare_inputs(body)
    if err:
        return err

    try:
        cache_key = hashlib.sha256("||".join(
            [ctx["rulebook"], ctx["subject"], ctx["eval_date"].isoformat(), "cgo"]).encode("utf-8")).hexdigest()
        cached = _grc_cache_get(cache_key)
        if cached is not None:
            return jsonify(cached)
        if not ANTHROPIC_API_KEY:
            return jsonify({"error": "ANTHROPIC_API_KEY not configured."}), 500

        base_messages = [{"role": "user", "content": _grc_user_message(ctx)}]
        raw, result = _grc_model_call(SYSTEM_PROMPT_GRC_CGO, base_messages, 3072)
        issues = _grc_cgo_consistency_issues(result, ctx["rulebook"], ctx["date_deltas"])
        if issues:
            correction = (
                "CONSISTENCY CORRECTION REQUIRED. Your previous answer was internally inconsistent:\n- "
                + "\n- ".join(issues)
                + "\nRe-evaluate carefully using the EVALUATION DATE and the DATE REFERENCE TABLE, then return the full JSON again, "
                  "fully consistent, following the CONSISTENCY RULES. Use the most specific applicable Rulebook label, keep every verdict field a single final decision with no self-correction in the text, and describe consequences only in the Rulebook's own terms."
            )
            try:
                raw2, result2 = _grc_model_call(
                    SYSTEM_PROMPT_GRC_CGO,
                    base_messages + [{"role": "assistant", "content": raw}, {"role": "user", "content": correction}],
                    3072)
                result, issues = result2, _grc_cgo_consistency_issues(result2, ctx["rulebook"], ctx["date_deltas"])
                result["consistency_retry_used"] = True
            except (json.JSONDecodeError, ValueError, KeyError, IndexError):
                pass  # keep the first answer; its warnings are reported below

        result["evaluation_date_used"] = ctx["eval_date"].isoformat()
        result["ignored_test_metadata_fields"] = ctx["removed"]
        if issues:
            result["consistency_warnings"] = issues   # shown to the user; never cached
        else:
            _grc_cache_put(cache_key, result)
        return jsonify(result)

    except json.JSONDecodeError:
        return jsonify({"error": "The assessment response was too long and got cut off. Try shorter input."}), 500
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/grc-cgosti", methods=["POST", "OPTIONS"])
def grc_cgosti_http():
    """
    CGOSTI GRC — Complex (CGOSTI) mode: full five-layer assessment, one layer
    per call, matching the Adversarial Checklist pattern. Dynamic verdict /
    dimension vocabulary read from the Rulebook. Shares the evaluation-date and
    answer-key-stripping safeguards with CGO mode.
    """
    if request.method == "OPTIONS":
        return _grc_options_response()

    body = request.get_json()
    if not body:
        return jsonify({"error": "Invalid JSON"}), 400
    layer = (body.get("layer") or "").strip().lower()
    VALID_LAYERS = {"goal", "objectives", "strategy", "tactics", "innovations"}
    if layer not in VALID_LAYERS:
        return jsonify({"error": f"'layer' must be one of: {', '.join(sorted(VALID_LAYERS))}"}), 400
    ctx, err = _grc_prepare_inputs(body)
    if err:
        return err

    try:
        cache_key = hashlib.sha256("||".join(
            [ctx["rulebook"], ctx["subject"], ctx["eval_date"].isoformat(), "cgosti", layer]).encode("utf-8")).hexdigest()
        cached = _grc_cache_get(cache_key)
        if cached is not None:
            return jsonify(cached)
        if not ANTHROPIC_API_KEY:
            return jsonify({"error": "ANTHROPIC_API_KEY not configured."}), 500

        messages = [{"role": "user", "content": _grc_user_message(ctx, f"\n\nLAYER TO ASSESS THIS CALL: {layer}")}]
        _raw, result = _grc_model_call(SYSTEM_PROMPT_GRC_CGOSTI, messages, 2048)
        result["evaluation_date_used"] = ctx["eval_date"].isoformat()
        result["ignored_test_metadata_fields"] = ctx["removed"]
        _grc_cache_put(cache_key, result)
        return jsonify(result)

    except json.JSONDecodeError:
        return jsonify({"error": "The assessment response was too long and got cut off. Try shorter input."}), 500
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/adversarial-checklist", methods=["POST", "OPTIONS"])
def adversarial_checklist_http():
    """
    Runs the adversarial pressure assessment (Garry Cameron's Resource
    Constraints / Jurisdiction Conflicts / Information Gaps / Adversarial
    Intent) for ONE CGOSTI layer at a time, per the confirmed tab-based
    UI design (17/09/2026): the user selects a tab (Goal, Objectives,
    Strategy, Tactics, or Innovations) and clicks Transform then Audit
    for that tab specifically — not all five layers in one call.

    Unlike the Northstar compliance engine, this is NOT deterministic —
    assessing whether a design holds under adversarial pressure requires
    genuine judgement, not date arithmetic. temperature=0 and result
    caching (per rulebook+tactics+layer) are applied for maximum
    consistency, but this remains an LLM-driven assessment, not a
    calculated verdict. The output is explicitly framed as a structural
    read, never a confirmed validation.
    """
    if request.method == "OPTIONS":
        resp = jsonify({"status": "ok"})
        req_origin = request.headers.get("Origin", "")
        resp.headers["Access-Control-Allow-Origin"] = req_origin if req_origin in ALLOWED_ORIGINS else ALLOWED_ORIGINS[0]
        resp.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
        resp.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
        resp.headers["Access-Control-Max-Age"] = "3600"
        return resp, 200

    body = request.get_json()
    if not body:
        return jsonify({"error": "Invalid JSON"}), 400

    rulebook = (body.get("rulebook") or "").strip()
    tactics = (body.get("tactics") or "").strip()
    layer = (body.get("layer") or "").strip().lower()

    VALID_LAYERS = {"goal", "objectives", "strategy", "tactics", "innovations"}
    if not rulebook or not tactics:
        return jsonify({"error": "Both 'rulebook' and 'tactics' are required."}), 400
    if layer not in VALID_LAYERS:
        return jsonify({"error": f"'layer' must be one of: {', '.join(sorted(VALID_LAYERS))}"}), 400

    try:
        cache_key = hashlib.sha256((rulebook.strip() + "||" + tactics.strip() + "||" + layer).encode("utf-8")).hexdigest()

        if cache_key in _STRUCTURE_CACHE:
            encrypted_bytes = _STRUCTURE_CACHE[cache_key]
            result = json.loads(_fernet.decrypt(encrypted_bytes).decode("utf-8"))
        else:
            if not ANTHROPIC_API_KEY:
                return jsonify({"error": "ANTHROPIC_API_KEY not configured."}), 500
            client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
            msg = client.messages.create(
                model="claude-sonnet-5-5", max_tokens=4096,
                system=[{"type": "text", "text": SYSTEM_PROMPT_ADVERSARIAL_CHECKLIST, "cache_control": {"type": "ephemeral"}}],
                messages=[{"role": "user", "content":
                    f"INSTRUCTION RULEBOOK:\n{rulebook}\n\nTACTICS UNDER TEST:\n{tactics}\n\nLAYER TO ASSESS THIS CALL: {layer}"}]
            )
            raw = _msg_text(msg).replace("```json", "").replace("```", "").strip()
            result = json.loads(raw)
            encrypted = _fernet.encrypt(json.dumps(result).encode("utf-8"))
            _STRUCTURE_CACHE[cache_key] = encrypted

        return jsonify(result)

    except json.JSONDecodeError:
        return jsonify({"error": "The assessment response was too long and got cut off. Try shorter input."}), 500
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/northstar-transform", methods=["POST", "OPTIONS"])
def northstar_transform_http():
    """
    FIXED (28/08/2026, per Emmanuel's meeting feedback): previously this
    route asked Claude to independently judge each field's compliance
    status when generating the Objectives text — producing wrong,
    contradictory descriptions (e.g. an expired/contradictory field
    described as "compliant, no action required") that disagreed with
    the real, deterministic verdict.

    Now: evaluate_worker_compliance() runs FIRST, on the raw Subject
    JSON. Its real, verified findings are passed to Claude as ground
    truth. Claude's only job is to phrase each Objective in natural
    language — it must state the classification exactly as given,
    never re-derive or override it.
    """
    if request.method == "OPTIONS":
        resp = jsonify({"status": "ok"})
        req_origin = request.headers.get("Origin", "")
        resp.headers["Access-Control-Allow-Origin"] = req_origin if req_origin in ALLOWED_ORIGINS else ALLOWED_ORIGINS[0]
        resp.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
        resp.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
        resp.headers["Access-Control-Max-Age"] = "3600"
        return resp, 200

    body = request.get_json()
    if not body:
        return jsonify({"error": "Invalid JSON"}), 400

    source = (body.get("source") or "").strip()
    subject = (body.get("subject") or "").strip()
    if not source or not subject:
        return jsonify({"error": "Both 'source' and 'subject' are required."}), 400

    try:
        # Step 1: run the REAL, deterministic evaluation first. This is
        # ground truth — it does not depend on Claude in any way.
        try:
            subject_record = json.loads(subject)
        except json.JSONDecodeError:
            return jsonify({"error": "Subject must be valid JSON for deterministic evaluation to run."}), 400

        verified_result = evaluate_worker_compliance(subject_record)

        # Step 2: generate the natural-language Goal/Objectives, grounded
        # in the verified findings above — cached by a key that includes
        # the verified result, so a change in the real verdict correctly
        # invalidates any stale cached description.
        cache_key = hashlib.sha256(
            (source.strip() + "||" + subject.strip() + "||" + json.dumps(verified_result, sort_keys=True)).encode("utf-8")
        ).hexdigest()

        if cache_key in _STRUCTURE_CACHE:
            encrypted_bytes = _STRUCTURE_CACHE[cache_key]
            structured = json.loads(_fernet.decrypt(encrypted_bytes).decode("utf-8"))
        else:
            if not ANTHROPIC_API_KEY:
                return jsonify({"error": "ANTHROPIC_API_KEY not configured."}), 500
            client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
            msg = client.messages.create(
                model="claude-sonnet-5-5", max_tokens=4096,
                system=[{"type": "text", "text": SYSTEM_PROMPT_NORTHSTAR_SUBJECT, "cache_control": {"type": "ephemeral"}}],
                messages=[{"role": "user", "content":
                    f"SOURCE (policy):\n{source}\n\nSUBJECT (worker record):\n{subject}\n\n"
                    f"VERIFIED FINDINGS (ground truth — do not override):\n{json.dumps(verified_result, indent=2)}"}]
            )
            raw = _msg_text(msg).replace("```json", "").replace("```", "").strip()
            structured = json.loads(raw)
            encrypted = _fernet.encrypt(json.dumps(structured).encode("utf-8"))
            _STRUCTURE_CACHE[cache_key] = encrypted

        return jsonify({
            "goal": structured.get("goal", ""),
            "objectives": structured.get("objectives", []),
            "verified_result": verified_result  # exposed so the frontend can cross-check, not just trust the text
        })

    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/northstar-audit", methods=["POST", "OPTIONS"])
def northstar_audit_http():
    """
    Takes the raw Subject JSON record (not the AI-generated text) and runs
    the deterministic evaluate_worker_compliance() engine — the actual,
    verified color truth. The frontend matches these results onto the
    displayed Objectives lines by field name.
    """
    if request.method == "OPTIONS":
        resp = jsonify({"status": "ok"})
        req_origin = request.headers.get("Origin", "")
        resp.headers["Access-Control-Allow-Origin"] = req_origin if req_origin in ALLOWED_ORIGINS else ALLOWED_ORIGINS[0]
        resp.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
        resp.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
        resp.headers["Access-Control-Max-Age"] = "3600"
        return resp, 200

    body = request.get_json()
    if not body:
        return jsonify({"error": "Invalid JSON"}), 400

    try:
        result = evaluate_worker_compliance(body)
        return jsonify(result)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/evaluate-compliance", methods=["POST", "OPTIONS"])
def evaluate_compliance_http():
    """
    Deterministic Northstar Facilities Ltd compliance check. Takes a single
    worker record (JSON matching the poc_case format) and returns one of
    four states, computed via real date arithmetic — not LLM judgement.
    """
    if request.method == "OPTIONS":
        resp = jsonify({"status": "ok"})
        req_origin = request.headers.get("Origin", "")
        resp.headers["Access-Control-Allow-Origin"] = req_origin if req_origin in ALLOWED_ORIGINS else ALLOWED_ORIGINS[0]
        resp.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
        resp.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
        resp.headers["Access-Control-Max-Age"] = "3600"
        return resp, 200

    body = request.get_json()
    if not body:
        return jsonify({"error": "Invalid JSON"}), 400

    try:
        result = evaluate_worker_compliance(body)
        return jsonify(result)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/audit-compare", methods=["POST", "OPTIONS"])
def audit_compare_http():
    if request.method == "OPTIONS":
        resp = jsonify({"status": "ok"})
        req_origin = request.headers.get("Origin", "")
        resp.headers["Access-Control-Allow-Origin"] = req_origin if req_origin in ALLOWED_ORIGINS else ALLOWED_ORIGINS[0]
        resp.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
        resp.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
        resp.headers["Access-Control-Max-Age"] = "3600"
        return resp, 200

    body = request.get_json()
    if not body:
        return jsonify({"error": "Invalid JSON"}), 400

    source = (body.get("source") or "").strip()
    subject = (body.get("subject") or "").strip()
    if not source or not subject:
        return jsonify({"error": "Both 'source' and 'subject' are required."}), 400

    result = run_audit_compare(source, subject, include_structure=bool(body.get("include_structure")),
                               compare=str(body.get("compare") or "text").strip().lower())
    if "error" in result:
        return jsonify(result), 500
    return jsonify(result)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5001))
    app.run(host="0.0.0.0", port=port)
