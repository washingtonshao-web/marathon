# 去 AI 味：模式清单

Read the sections the script flagged (A for tallies/meta/notes/openers/repeats, B for sentence tells, C when the shape is wrong, D for narration, G for emails and notices). Fix by grade first (next section). Sources: blader/humanizer (Wikipedia "Signs of AI writing"), op7418/Humanizer-zh (31 patterns), hardikpandya/stop-slop, plus section A, which those miss.


## Grades: act, combine, or leave
Over-editing is the most common failure of these tools: they flatten text a person wrote well. So each pattern has a grade.
- **Act** on one sighting: tally sentences, talking about the document, internal labels (A); inflated words (B3); aphorism endings (B6); an opening that repeats the title or a customer-service tone (B10); English slop words; one stock frame used 3+ times.
- **Combine**: fix only when the same paragraph has another tell, or the page is over 1.5 tells/1k: 不是X而是Y used once or twice (B1), signposts (B2), threes and four-character runs (B4), 进行/stacked 的/被 (B5), colon labels (B7), dashes (B8), vague attribution (B9), a hedge.
- **Leave**, never edited on its own, because people write these all the time: one parallel structure; one dash; ordinary connectives (但是、因此、另外, however, so); passive voice in methods; 首先/其次 in a real sequence of steps; a short list whose items really are parallel; the author's own idioms and dialect; direct quotations; sentence length as it is (never force variation to beat a metric).
- **By register** (SKILL.md step 0). Internal: fragments, X：Y lines, parallel triplets, colloquial asides (真的、咱、别), "！！！", "VS" and "=" are the owner's own habits there, so Leave them. Formal: colloquial asides and exclamation marks (except one closing line) are Act. In every register 值得注意的是、综上、总之, customer-service openings and closings, and English slop words stay Act.
- **No change is a valid result.** When the script says LEAVE AS IS and the text passes the read-aloud test, say so and return it untouched. Text the owner wrote gets Check mode unless the owner asks for a rewrite.

## A. The report machine (deliverable level; check these first)
| Pattern | Looks like | Do instead |
|---|---|---|
| Tally sentences | "12 条判断：6 条倾向发生，4 条倾向不发生"; "五个信号"; "三大趋势" | Say the most important judgment itself. Counts belong in a table header, if anywhere |
| Talking about the document | "判断按照到期、事件复核和非新闻热度写"; "本页/本节/本站编码"; "口径"; "下文将" | Delete. The reader wants the subject, not the method. Method goes on the method page |
| Annotation everywhere | "截至 2026-11-03" on every card; "来源：…" under every chart; [S299] in running text | One as-of date per page (footer). Sources in a drawer, footnote or method page. Body text: ≤1 note per 150 characters |
| Internal labels shown to readers | J1, X3, Ex14, pipeline names, file names, "Exhibit" | Use the plain name ("中国新药出海"), number charts only when presenting |
| Format borrowed from the wrong genre | Executive summary, numbered Exhibits and rating cards for what is a talk to colleagues | Match the occasion (below) |
| Hedge stacks | "概率为主观估计，不是统计置信度，事件定义见判断卡" on each item | Say it once, where it first matters |
| Everything qualified, nothing said | Five caveats per number; no sentence that takes a side | Lead with the view; give the one caveat that would change it |
| One stock frame on repeat | "不等于" ×13, "两件事 / 三件事 / 五句话" ×12, "对我们意味着" ×17 across one talk | Fine once; from the third use it reads as a template. Vary it or just say the thing (`ai_tells.py` counts repeats site-wide) |

## B. Sentence patterns (Chinese)
| # | Pattern | Example | Fix |
|---|---|---|---|
| 1 | 不是 X，而是 Y / 并非…而是 / …，而非… | "下一步不是取消分型，而是验证一线" | State Y: "下一步要验证一线、耐药谱和治疗窗" |
| 2 | Signposts and wrap-ups | 首先/其次/最后；值得注意的是；总的来说；综上 | Cut; let order carry the logic |
| 3 | Inflated words | 赋能、闭环、抓手、底层逻辑、重塑、里程碑式、标志着、彰显、全景、深度洞察 | The concrete verb or number |
| 4 | Forced threes and four-character runs | "安全可控、精准高效、全面覆盖" | Two specifics beat three slogans |
| 5 | 进行 + verb, stacked 的, 被 chains | "进行了分析"; "公司的产品的检测的灵敏度" | "分析了"; break the noun chain |
| 6 | Aphorism endings | "这才是真正的护城河。" | End on the fact or the next step |
| 7 | Colon-label sentences everywhere | "判断：…" "含义：…" "风险：…" on every line | Use labels in tables, sentences in prose |
| 8 | Dashes as all-purpose glue | "——" several times a paragraph | Comma, full stop or a new sentence |
| 9 | Vague attribution | "业内普遍认为"; "有观点指出" | Name who, or drop it |
| 10 | Opening that repeats the title; customer-service tone | "关于 ADC，以下是…"; "希望对你有帮助" | Start with the point |

English text: no "delve, pivotal, underscore, landscape, seamless, leverage, testament, navigate the", no "not just X but Y", no em-dash chains, no paragraph ending in a punchy one-liner, vary sentence length.

## C. Format must fit the occasion
Decide the format from what the user will do with it, in their words, before the look. A style reference ("像券商报告那样精致") sets polish, not genre.
| Occasion | Shape | Voice |
|---|---|---|
| Internal talk / 内部分享 / 讲课 / 演讲 | A story in 15–30 slides-worth of sections: why it matters to us → what happened (headline studies, plenary first) → what it means → what to watch; a primer for any technology the audience may not know (e.g. ADC, mRNA vaccines, MRD) | First person plural, spoken: "我们看到…", "这意味着我们…"; short sentences; one idea per screen; speaker notes carry detail |
| Report to read / 报告 | Answer first, sections by question, evidence under each | Plain, precise, still human |
| Tool / atlas / database | Search and filters first, prose minimal | Labels and help text only |
Missing sections the audience expects (the plenary studies at a congress talk; a primer before jargon) are content gaps, not style issues.

## D. Narration and voice (films, TTS)
- Write for the ear: ≤25 characters per spoken clause; one number per sentence, two at most; round numbers ("约七成") unless the exact value is the point; never read a list of values ("零点二七、零点二九、零点四一") or letters ("P D L 一": say "PD-L1" as people say it).
- The voice is chosen by listening, not by a reviewer reading a transcript: make 2–4 samples of the same paragraph (compare at least two voices of the kind the film needs), and pick the most natural one yourself (name it in the report). It is scored with the narration like any other item; no sign-off from the user is needed.
- Subtitles follow the spoken words, not the written page.
- A script can be clean sentence by sentence and still sound machine-made; the shape gives it away (`--spoken` counts these). One talk's films: 0 sentence tells, and the owner heard them as "非常 AI 化".

| Pattern | Looks like | Do instead |
|---|---|---|
| Route signs | "先说代价……再说药从哪里来……最后说检测" | Open with the view; let each point start with its subject |
| Ending restates the opening | Opening lists toxicity / evidence / finding patients; ending lists them again | End on the one thing to watch or do next |
| Attribution chain | "作者认为……点评的专家提醒……讨论嘉宾建议……" in every paragraph | One quoted voice where it carries weight; the rest in our words |
| No view of our own | Every judgment is someone else's | Say what we think ("我们觉得…，因为…"); the talk exists for that |
| Footnote read aloud | "五项对十二项，数的是…；九成五和百分之七，说的是…" | Denominators and definitions go on screen or the site; say the number in a sentence that already makes the base clear |
| Unnamed drug or trial | "一个肺癌靶向组合"; "乳腺癌里一个新的 ADC" | Name it as people say it ("赛沃替尼加奥希替尼") |
| Closing hedge | "会议上的比例不能代表全球全年" | Put the one limit where the claim is made, or drop it |
| Fixes stacked as caveats | Each review round added a clarifying clause | After accuracy fixes, re-read the whole script aloud and rewrite it as speech |

## E. Chat replies (WeChat / IM), from 2026-11-20 blind tests against real public chats

Test: a blind judge (GPT-6 Astra) sees {our reply, the real human's next reply} on the same context and picks the AI one; 50% = cannot tell. Held-out items: about 120 casual (60 raw WeChat/QQ exports, 30 from two Hugging Face personal dumps with loose pairing, 30 Weibo comment chains) and about 80 business (30 business-WeChat from about 5 conversations, 25 JD and 25 Taobao customer-service), drawn from a pool of about 7,500 extracted reply items. A few pairs drop out per run.

**Business (formal but human).** Two bundled rewrites (v14, then v14.1) lowered pick-out from 96% to 64% when the AI had no materials (29 vs 3 items, p < 0.001), and from 80% to 47.5% when it was given the facts the human used, as neutral notes (27 vs 1, p < 0.001). The 64% is the production-like figure; 47.5% is a best case with the answer's facts supplied. Limits: n = 80 (±11 points); single-reply AUC is still 0.62, so a judge reading one reply alone still often tells; a second judge (Claude Fable) picked the AI 100% of the time for both old and new versions, keyed on the human side's platform macros, typos and missing punctuation, so the gain is shown with GPT-6 Astra only; the business-WeChat part rests on 30 items from about 5 conversations and was not scored separately; replies also became 44% shorter (32.9 → 18.5 characters per turn), which may explain part of the gain; the old version was not regenerated, so generation variance in business is unmeasured.

The tells below are the reasons the judge cited for catching business replies. They were fixed together in the two bundles; no row was tested on its own. Use them as a checklist.
| Tell the judge cited | What v14/v14.1 does instead |
|---|---|
| "这个我确认下回您" plus asking for an order number or screenshot | Say who you will ask, plainly ("我问下仓库"), at most once per chat; ask for an order number only when it is really needed |
| Apology → explanation → solution, "这个情况我很重视", "理解您的心情" | Answer the one thing they care about (what, when) in one sentence |
| Answering every point; restating their words or earlier facts | Answer the most urgent point; the rest when asked |
| Unasked conditions and alternatives ("要是……再……", a "一般……不过……也可能……" chain of caveats) | Give the core fact only |
| Tidy summary of messy facts; generic well-wishes ("路上注意安全") | Fragments are fine ("麦田。", "对的", "好嘞好嘞"); no well-wishes unless on topic |
| "我这边/我们这边" openings; switching 您 ↔ 你 | Follow their address and keep it |
| Deferring on general trade knowledge (typical refund times, couriers, how a platform works) | Say general trade knowledge in one hedged clause ("一般两三天"); our own prices, stock, dates, terms and commitments only from the materials |
Do not imitate platform macros, 亲, typos or missing punctuation to beat a judge: that is what a strong judge keys on, and it costs professionalism.

**Friends and family (casual).** Keep v11.3 (one short message, space pauses, invents freely). Two generations of v11.3 scored 57.5% and 66.4% on the same items (single-reply AUC 0.505, one run). Five prompt variants gave no detectable gain against the regenerated v11.3 (per-item sign tests, all p > 0.1; this test cannot see effects under about 15 points):
| Variant | Pick-out | Result |
|---|---|---|
| 2–3 short messages per reply, stickers, reactions (v12) | 71% | No detectable gain (p = 0.58) |
| One detail, few questions, no solving (v11.4) | 60% | No detectable gain (p = 0.34) |
| Sidestep, tease, sticker-only when not asked (v11.5) | 63% | No detectable gain (p = 0.57) |
| Commas instead of space pauses (v11.3c) | 75% | No detectable gain (p = 0.17) |
| Occasional one-word reactions (v11.3a) | 73% | No detectable gain (p = 0.27); one-word replies stayed at 0 of 120 |
Do not add bursts, stickers, sidestepping or one-word reactions by instruction: they were tried and did not help. (Image stickers were dropped from the test data; text emoji codes such as [捂脸] appear in about 7% of the human replies.) What the judge cited when it caught casual replies — too complete, invented realistic specifics ("改了六版"), either/or follow-up questions, echo-confirming ("对 最多就五个小时"), follow-up promises ("问完告诉你"), unasked advice — are worth avoiding, but the fixes tried for them did not measurably help. Family chat was not tested (almost no public data).

**Measuring.** Feature gaps (length, bursts, punctuation, particles, 您, emoji) tracked the judge in business (gap 0.40 → 0.29 → 0.26 as pick-out fell 80 → 62 → 47.5) but not in casual chat (v12 cut the gap 0.35 → 0.30 with no gain): use them to find candidates, and let the blind pair judge decide. In 3 re-judges of the same replies the judge moved ≤5 points; one regeneration of the same prompt moved 8.9 points — so compare versions item by item against a regenerated baseline. Give the AI the facts the human had (as neutral notes), and also test without them: with them you measure style, without them you measure what users will see.

## F. Research papers: content-level signals, from decipher blind rounds r24, r38, r39 (2026-11)
Three rounds of four AI-written journal papers against matched human papers: one judge rose 3.75 → 5.25, the other stayed at 5.25, the rank never moved, and AI detection stayed at 91–98% (humans 2–6%) even after r38 brought every counted signal down to human levels. Judges named content, not wording. Measure papers with `ai_tells.py <draft> --genre <genre>/baseline.json` (a baseline made with `--make-baseline` from human papers of the genre), then check these by reading. Its suggested genre_fit cap is 10 for 0–3 flags, 8 for 4–5, 6 for 6–7, else 4; on the two human corpora 95–96% of the papers get 10 (2026-11), so a lower cap is worth reading, not proof:
| Signal | What judges cited | Fix |
|---|---|---|
| Algorithmic measurement as the core evidence in a genre that argues from objects and texts | "statistics in place of reading the material" | S0: choose the genre that carries this evidence (digital humanities, quantitative venue), or put the material first and the numbers in support |
| Only secondhand or web sources | no excavation reports, plates, archives; citations to websites | S1: get the primary sources; log `secondhand` honestly and cite "转引自" |
| Same skeleton in every paper of a batch | identical section moves and transitions across the four papers | S4: rotate the genre model's skeletons |
| Unchecked novelty ("首次", "novel", "first") | claims that predecessors had made | S2: novelty check with three outcomes; use the field's own words |
| Conclusions stronger than the evidence | "可定" on one weak line of evidence; causal words on associations | S3: CLAIMS.md; the conclusion never exceeds the strongest row |
| Symmetric hedging and tidy limitations section where the genre has none | a "局限" section in a 考释; balanced caveats after every claim | Put limitations where and as long as the genre puts them |
| Clean, uniform text against OCR'd human scans | text quality itself gave the side away in blind tests | A test artifact: put both sides of a blind comparison through the same conversion; never add typos to the paper |
Trading content for a lower count loses twice: r39 cut method detail, reproducibility fell from 7 to 4–5, and detection did not drop.

## G. Emails, notices and messages to colleagues
| Part | Do | Avoid |
|---|---|---|
| Subject | The result or the ask: "备份服务器：停用了 3 号和 4 号账号" | "关于……的情况说明", "Update", "Quick question" |
| First lines | What happened or what you need, in one or two sentences | Background first; "希望你一切都好"; "我写这封邮件是想……"; "I hope this finds you well" |
| Body | At most 3 short paragraphs: cause and the few numbers the reader acts on → what you did, and how to undo it → what you need from them. Answering someone's questions: a numbered list that follows their points is fine | Full logs, every number, headings, bold, bullet lists where a sentence works |
| Ask | One ask, with a date when it matters | Several asks; "请知悉" with no action |
| Close | "谢谢！" or the name, in the recipient's register | "如有任何问题请随时联系"、"期待您的回复"、"希望对你有帮助"、"Please don't hesitate to reach out" |

- Length follows what the reader must do: a status note about 150 字 / 120 words; an ask with evidence at most about 400 字 / 250 words. Long detail goes in an attachment or link.
- Changed something on someone else's system: say what, when, that nothing else changed, and how to revert it.
- Write as the sender would talk to this person; an email to a colleague is not a report.
