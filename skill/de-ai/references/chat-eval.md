# Measuring chat replies (blind pair test)

For WeChat / IM replies written as a person. The prose script (`ai_tells.py`) does not measure this: a chat reply is judged against what a real person replied in the same place. The numbers behind it are in `patterns.md` section E.

## Recipe
1. **Data.** Public real two-person chats (Sources below). Hold out by conversation, not by message; freeze the holdout and never tune on it. At least about 120 pairs per register (casual, business). Each item: the context (last turns), the real human's next reply, and for business the facts that reply used.
2. **Generate** the AI reply for each context through the production path: the same prompt, filters, full-stop handling and message splitting the user's chats get. A bench that skips the production filters measures a different product.
3. **Business: run twice.** Extract the facts in each human reply into neutral notes (facts only, no wording). Run once with them as materials and once without. With them you measure style; without them you measure what users will see.
4. **Judge.** A strong model from another vendor than the one that wrote the replies, two kinds:
   - paired: {our reply, the human reply}, randomised A/B, "which one is the AI?"; the score is pick-out rate, 50% = cannot tell;
   - single: one reply alone, 0–100 "how likely AI"; report AUC.
   Batches of 20. Re-judge once with reshuffled batches; expect it to move up to about 5 points.
5. **Compare** item by item against a freshly regenerated baseline (one regeneration of the same prompt moved casual scores 8.9 points), with a sign test on the items where the two versions differ. Count a round as improved only at p < 0.05 and about 15 points or more (a rule of thumb from 1 regeneration and 3 re-judges; the 2026-11-20 business baseline was not regenerated).
6. **Iterate.** Read the judge's reasons on caught items, fix the top 3 in the prompt, repeat. Stop after 3 rounds without improvement.
7. **Optional second judge** (Claude Fable): it can saturate at 100% by keying on platform macros, typos and missing punctuation in the human side. Report it as a limit; do not chase it by imitating those.

Feature gaps (length, bursts, punctuation, particles, 您, emoji vs the human replies) find candidates fast. They tracked the judge in business but not in casual chat, so the pair judge decides.

## Sources (2026-11-20)
| Register | Source | Use |
|---|---|---|
| Casual | Personal WeChat/QQ exports on GitHub and ModelScope (9 uploaders, 22 dialogues, timestamps) | Core of the casual test |
| Casual | Hugging Face Humbleguava/Personal_Wechat_Msg, Sanbei101/wechat-zl (2 people, loose pairing) | Style statistics |
| Casual | MMChat, PersonalDialog (Weibo) | Variety |
| Business | WeChat-MDR (12 volunteers; business part ≈5 conversations) | Business WeChat |
| Business | JDDC, Taobao ECD | Customer service (platform register, 亲 and macros) |

Not found: public company-to-company WeChat, family chat. Raw dumps contain real names: keep them internal and report aggregates only.
