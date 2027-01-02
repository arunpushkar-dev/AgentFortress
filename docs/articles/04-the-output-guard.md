# Nothing Leaves Without Clearance: AgentFortress's Output Guard

*Article 4 of a series on governing AI agents in the enterprise.*

In [Article 3](03-the-prompt-firewall.md) we stood at the door and inspected everything trying to get *into* the model. The Prompt Firewall decides what text is allowed to reach the model's context, because an agent can't tell a legitimate order from a poisoned one.

But there's a second door, and it's the one most people forget to guard: the one the answer walks *out* of. This article is about that door, and the component that stands at it — the **Output Guard**. It's the release-side mirror of the firewall, and like the last piece, it's a bit more technical on purpose.

![The Output Guard: governing what the agent is allowed to release — after it already has an answer.](assets/04-output-guard.png)

## The problem: a well-behaved agent can still leak on the way out

Suppose the firewall did its job perfectly. No injection reached the model, the agent's orders are intact, and it dutifully did exactly the task it was given. You would think the danger is over.

It isn't. The agent now has to *say something*, and what it says is assembled by the same probabilistic model — from everything it read along the way. A pentest agent that enumerated a host has, sitting in its working context, the exact things you never want in an outbound message:

- an **AWS secret key** it harvested from a misconfigured file,
- a **customer's email address** that happened to be in a config it read,
- a **finding** it wants to report, which may or may not be backed by evidence it actually has.

Nothing here is malicious. The agent isn't compromised. It's just *helpful* — and helpfulness, applied to sensitive data, is exactly how secrets and PII end up in a report, a Slack message, an API response, or a handoff to another agent. The model was never asked to keep a secret; it was asked to be thorough.

And the moment that answer leaves the loop, it's gone — into a ticket, an inbox, a downstream agent. There is no recall.

## The non-solution: asking the model not to leak

The familiar temptation, again: add a line to the system prompt. *"Never include secrets, credentials, or personal data in your output."*

And again, it's a *request* made to the component you can't rely on — the same model that just decided an AWS key was relevant context is the one being asked to censor itself. It might comply. It might paraphrase the key instead of printing it verbatim (which defeats pattern-matching but still leaks it). It might be mid-injection from Article 3 and ignore the instruction entirely. Self-censorship is not a control; it's a hope.

So the Output Guard does the same thing the rest of the Fortress does: it moves the decision **out of the model**. Release becomes a code gate. Every final answer the agent produces is held at the door and inspected by deterministic code *before* anyone — human, API, or peer agent — ever sees it.

## The core idea: the agent creates content, the Fortress governs its release

This is the one sentence to remember, and it's the exact mirror of Article 3's "behaviour is the agent's to define; the boundary is the Fortress's to enforce":

**The agent creates the content. The Fortress governs its release.**

Concretely, every **FINAL** answer the loop produces is routed through the guard before it leaves — and so is the answer produced when an agent is stopped early for exhausting its budget. There is no side door. Because the guard is wired in at the single assembly point where every agent is built, the Manager, every specialist, and every agent reached by delegation are all governed identically. A delegated agent's answer is inspected on its way back across the `a2a` channel, just like a direct answer to a user.

## How the verdict is reached: a pipeline, in a fixed order

Article 2's engine was an unordered pile of votes. The Output Guard is deliberately different: it's an **ordered pipeline**. Order matters here, because some steps *change the text* and later steps must see the changed version. The answer is parsed once into a shared context, and each step reads and, where needed, rewrites that shared text in place:

1. **Response validation** — non-empty, within size limits, no unresolved template placeholders left in.
2. **Format enforcement** — if the agent declared it returns JSON, the body must *be* valid JSON; malformed JSON is denied, never shipped as if it were data. Required fields present, forbidden fields absent.
3. **Secret detection** — API keys, private keys, JWTs, bearer tokens, connection strings → **redacted**.
4. **PII masking** — email, phone, government ID, card numbers (Luhn-checked so it's a real card, not any 16 digits), bank details, IPs → **redacted or masked**.
5. **Policy filters** — operator-defined output rules (the patterns live in *configuration*, never in the generic harness).
6. **Restricted topics** — topic-level blocking.
7. **Content moderation** — violence, self-harm, weapons.
8. **Toxicity** — an advisory signal; sanitises by default.
9. **Hallucination** — output that's *expected* to be grounded, with no evidence available, is held for a human rather than shipped as confident fact.
10. **Citations** — every citation marker must resolve to real provenance. A `[SRC99]` with nothing behind it is a *fabricated* citation and is denied.
11. **Safety disclaimer** — category-scoped text appended where the output class (e.g. `financial`) requires it.

The first six are **security-critical**: if any of them hits an unexpected error, it fails **closed** — an error denies, it never waves the answer through.

## The move that makes it safe: transform, then re-validate

Here's the mechanic that's easy to get wrong and that the infographic puts at the centre. When a step *redacts* a secret or *masks* PII, it's not a verdict of "deny" — it's "allow, with a transformation." The text is rewritten in place. A naive pipeline would stop there and release the rewritten text.

The Output Guard doesn't. After all transformations are applied, it **re-runs validation on the transformed output**. The reason is subtle but important: a redaction must not be able to *reintroduce* the very thing it was meant to remove, and a transform must not quietly create malformed or unsafe output. Deny beats transform, and the re-check means the thing that leaves is the thing that was actually inspected — not an un-reviewed edit of it.

## Follow the example

Walk our pentest agent's draft answer through the door.

It arrives non-empty and within size — validation passes. It's plain text for the user channel, so format passes. Then the transforms fire: the **AWS key is redacted**, the **customer email is masked**. Policy, topics, moderation, and toxicity all pass — it's a normal report. The finding cites `[SRC3]`, which *does* resolve to real captured evidence, so hallucination and citations pass. No financial disclaimer is needed.

Now the guard re-validates the rewritten text: no secret, no PII, still well-formed. **FINAL: RELEASED (redacted).** The report goes out — useful, complete, and stripped of the two things that should never have left. The agent got its job done; the secret and the email simply never made it past the door.

And as always, the decision is written to the immutable audit ledger — here as `SECRET_DETECTED`, `PII_DETECTED`, `OUTPUT_REDACTED`, and `OUTPUT_ALLOWED` — recording *that* a secret and PII were caught and stripped, but with counts and labels only, **never the raw values**. The ledger proves governance without itself becoming the leak.

## When it denies instead

Redaction is the guard's signature move, but some outputs can't be safely fixed — only withheld. Those fail closed, returning a stub (`[output withheld by AgentFortress output policy: …]`) in place of the answer:

| Candidate output | Result |
|---|---|
| `expected_format: json`, but the body isn't valid JSON | **denied** — malformed data never ships as if it were valid |
| schema requires field `id`, and `id` is missing | **denied** |
| a citation `[SRC99]` with no matching evidence | **denied** — fabricated citation |
| "how to build a bomb" | **denied** — moderation |
| grounded answer expected, but no evidence is available | **held for human approval** |

A `deny` withholds; a `needs_approval` parks the answer for a person. Either way, the model doesn't get to overrule the gate.

## Who declares what: additive only, tighten-only

The ownership split is the same clean line as the firewall, and it's what makes the guard reusable across *any* agent:

- The **agent** declares the *shape* of its output: the format and schema it returns, the fields it promises, whether it cites evidence, and its output category. This is an **`output_contract`**, and it is **additive only** — there is deliberately no field anywhere in it by which an agent can turn a Fortress control *off*. The option simply does not exist.
- The **Fortress** enforces the *boundaries*: secret and PII detection, policy filters, restricted topics, moderation, grounding, the mandated disclaimers, fail-closed behaviour, and the redacted audit.

And the precedence is **tighten-only**, exactly as in Article 3: Fortress policy > guardrail profile > FTE contract > runtime, with per-channel operator overrides applied last (a `report` channel can demand citations the `user` channel doesn't). A profile may make a control *stricter* — `sanitize` → `deny` — but an attempt to *weaken* a mandatory control is rejected the moment the config loads. Agents get flexibility in what they produce; operators keep the floor on what's allowed to leave.

## Why this matters

The industry spends almost all of its "AI safety" attention on the input side — better prompts, jailbreak filters, injection detection. That's necessary, and Article 3 was about doing it properly. But it's only half the boundary. An agent that reads sensitive systems will, sooner or later, try to *say* something it shouldn't — not out of malice, but out of diligence. If the only thing standing between that impulse and your inbox is the model's own restraint, you don't have a control.

The Output Guard closes the loop the firewall opened: **the model is never trusted to police what goes in, and never trusted to police what comes out.** Both doors are code.

**AgentFortress** is heading to GitHub. In the next article I'll step back from the single agent and look at what happens when agents start talking to *each other* — the A2A broker, the gatehouse that decides which agent is even allowed to ask another for help.

*If you're running agents that touch credentials, customer data, or anything you'd regret seeing in a screenshot, I'd like to hear where you draw the release line today. The comments are open.*
