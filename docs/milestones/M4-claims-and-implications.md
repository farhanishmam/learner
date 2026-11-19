# Milestone 4: Claims and implications

Due 19 November 2026. Participants: P1, P2, P3, P5, P6 (there's no P4). App: Learner Research, going from V0 to V1.

Back to [all milestones](README.md). Previous: [M3: Data and initial analysis](M3-data-and-initial-analysis.md).

In M4 we coded every session into help-seeking episodes, compared participants and worked out what the evidence supports. Then we turned each recurring pain point into a change to how Learner Research works, and together those changes make up V1.

Participants appear only by study ID. Screenshots are from the V1 study page for *Attention Is All You Need* (Vaswani et al., 2017), generated at Quick depth.

- [1. Revisions to M3](#1-revisions-to-m3)
- [2. Data and coding](#2-data-and-coding)
- [3. Claims](#3-claims)
- [4. Four design needs](#4-four-design-needs)
- [5. What we changed in Learner Research](#5-what-we-changed-in-learner-research)
- [6. Traceability: evidence to change to code](#6-traceability-evidence-to-change-to-code)
- [7. Limitations and other explanations](#7-limitations-and-other-explanations)

## 1. Revisions to M3

- Each participant read one paper, so we report how they looked for help with that paper. We can't compare familiar and unfamiliar papers the way the original research questions proposed.
- We built a codebook. Episodes are coded by goal, trigger, action and resource, prompt, reason and outcome (section 2).
- M3 looked at each participant separately. M4 compares them on triggers, resources and how they used AI answers.
- Each finding names the participants behind it and keeps one-off examples apart from patterns we saw in several people.

Here's the research question as it stands now: *How do graduate students seek help while reading research papers? What triggers these moments of help-seeking, what resources do they use, and how do they integrate AI-generated support with the original paper?*

## 2. Data and coding

Five participants (P1, P2, P3, P5, P6), each reading one paper they chose, gave us 37 help-seeking episodes. AI came up in 20 of them. In at least 14 of those 20, the coded sequence also shows the reader reading the paper, going back to a section, taking notes or reading on, before or after the AI step.

Pre-session familiarity (1 to 7):

| | Area | Topic | Methods | Seen the paper? |
|---|---|---|---|---|
| P1 | 7 | 6 | 2 | Title or abstract |
| P2 | 5 | 5 | 5 | No |
| P3 | 7 | 4 | 3 | Title or abstract |
| P5 | 6 | 5 | 5 | No |
| P6 | 2 | 2 | 1 | No |

P6 was reading well outside their area. Their PI had asked them to judge whether a benchmark suited their study.

The codebook:

| Code | What it records | Values |
|---|---|---|
| Goal | What the reader was trying to understand or find | Free text |
| Trigger | What started the episode | Unfamiliar concept, forgotten information, unclear explanation, ambiguous figure label, checking their understanding |
| Action and resource | What they did | Reread the paper, read further, return to a section, take notes, search in the paper, search the web, ask AI, follow a citation, ask for a different explanation, check an answer, skip, move on |
| Prompt or lookup | The exact prompt or query, or the part of the paper consulted | Free text |
| Prompt category | What kind of question it was | Refresh memory, seek new knowledge, clarify content, check understanding, apply to own research |
| Reason | Why, backed by a quote or observation | Free text |
| Outcome | Did it resolve the episode? | Yes, no |

The coding is preliminary. Two researchers haven't yet coded the same sessions independently, so some episodes may get recoded (section 7).

## 3. Claims

### Claim 1. All five readers used AI to explain, clarify and check

Every participant used AI for at least one of these. The questions were short and about whatever was right in front of them, like a definition, a distinction or a confirmation.

> "What is the difference between external repetition and internal repetition" (P2, typed prompt, after marking a question mark in their notes)
>
> "I literally asked Claude like, why, why an undirected graph?" (P5, interview)
>
> "Tell me if I am right: This paper is about 3D (not 2D), the extension is saddle-saddle removal in comparison to earlier stuff." (P1, typed prompt after the abstract)

P1 even picked the model with this in mind: *"I know I do this because medium will agree with me generally."*

### Claim 2. AI worked alongside the reading

In at least 14 of the 20 AI episodes, the reader also read, went back to the paper or took notes. People moved between the paper, their notes, AI, citations and documentation. P3 checked Claude's explanation of an API against the official documentation, and P2 only took the question mark out of their notes once an answer had settled it.

> "Is it fine? For me, I want the focus on the paper. So I actually want that latency. Where I want it to do things on the side when I'm concentrating on the paper." (P1)
>
> "The way that I work is you may notice that my codex does not have notifications. Okay. That is intentional because I don't want it to disturb me when I'm thinking about something else." (P1)
>
> "But I still feel like there are, uh, parts of the paper which we need to read directly from the paper so that we could, uh. truly imbibe what the author is mentioning" (P6)
>
> "And kept reading and then at the end I'm like, okay, I've pretty much read everything or at least skimmed everything, but I still don't really understand the core method, which is an issue." (P5, after a simple AI explanation)

### Claim 3. Readers asked for the same idea in another form

P1 and P3 wanted the idea presented differently, as an implementation, a pipeline or a concrete example. P5 asked for simple examples too.

> "as though I am a computer science person who knows Python." (P1, typed prompt, asking for a mathematical procedure)
>
> "So all papers have this sort of a stage, right? So there is some pipeline, some framework in most papers, but most papers don't say that very directly after one, two comes, three comes, 4 comes and so on." (P1)
>
> "Making it do a really simple example." (P5, on the request that helps them most)

### Claim 4. How deep readers wanted to go depended on what they knew and what they planned to do

P1, P3 and P5 told the AI what they already knew or how they wanted things explained. P5 asked for a short account of the Leiden algorithm, saying *"I'm familiar with other clustering algorithms."*

> "Wanna open up a bunch more papers and like dig through 'em. I just kind of wanted the like 2-sentence Version that the paper didn't quite give me." (P5)
>
> "I'll reread it if I actually Want to implement it, and like I don't want to. I don't want to implement it if I don't understand why and like All the details." (P5)
>
> "But if I don't add any prompt like that or command in the prompt, what it does is just basically spits out what was in the paper, what they did, and that's not entirely helpful for me." (P3, on why they add "how can I add this to my project")

### Claim 5. Readers wanted control over the AI, and they judged its answers

They stated their background, asked for a level or a format, checked answers against other sources and threw out the ones that didn't hold up.

> "I think if there were some tools that could identify or maybe have some default options. That I can select, that would have been better" (P3)
>
> "I think if I say, if I say I want a concise summary, I want a concise summary, I never get one." (P5)
>
> "the Chatbot said, like, this benchmark won't be. Say, good for my use case for exploring into the current generation of open source models, but… But I feel the unique nature of the dataset makes it, uh, more, uh, makes it a tad bit suitable for my use case." (P6)
>
> "So I have to manually look up the paper name or the author name it mentioned and find that it's a completely hallucinated resource." (P3)

In the end P6 rejected that advice: the AI's suggestions didn't look convincing to them.

### How this fits earlier work

This fits Fu et al. (2026), who found that students often use AI for comprehension support. Our participants kept reading while the AI answered, went back to the paper and asked follow-ups, so in this sample AI more often supported active reading than replaced it. Within a single session they switched between clarifying concepts, tracing citations, comparing prior work and asking about implementation. That suggests a reading tool needs more than one fixed kind of help.

## 4. Four design needs

| Need | Who | The evidence in one line |
|---|---|---|
| 1. Explanations matched to what the reader knows, with code, pseudocode, diagrams or examples on request | P1, P5 | P1 wanted Python and a pipeline; P5 wanted a two-sentence version instead of reading more papers |
| 2. Show where an answer comes from, and help readers check their reading | P1, P2, P3 | P3 had seen AI invent references; P1 asked AI to confirm their reading; P2 used a summary to find what they missed |
| 3. Control over context: defaults, separate threads, what the AI may draw on | P1, P3, P6 | P3 added "No need to give me the coding details" and "doesn't take any other context from my other chats" to prompts and had to "prompt it every time"; P1 forked chats and switched chat memory off; P6 wanted later work that cites the paper |
| 4. Adapt to the reading goal | P3, P6 | P3 had to add "how can I add this to my project"; P6 read to decide whether to adopt a benchmark |

There were smaller needs too: shorter answers to simple questions (P2, P5), a rough dry run of a paper's released code to check its evaluation (P6), and a way to see which parts earlier readers found hard, the way video players show the most-replayed moments (P1).

> "I wish It would be a little bit shorter, um, maybe a little bit more straight to the point so that I don't have to read so much." (P2)
>
> "However, the thing that I would really like it to have is to have actually cached this paper, because I won't be the first guy reading this paper. Someone else would have also read the paper." (P1)

## 5. What we changed in Learner Research

We changed the app's workflows to meet the needs above wherever the data was strong enough. Each subsection starts with the pain point and the evidence, then says what changed and shows it on the *Attention Is All You Need* page. V1 covers needs 1 to 3. Need 4, the reading goal, isn't built yet (5.8).

### 5.1 Ask without leaving the paper: highlight-and-ask

Readers kept the paper and an AI chat side by side and kept switching between them to ask things. They wanted answers in the context of the paper, and they didn't want to stop reading.

> "I'm downloading the PDF and I'm gonna put it in my Claude chat." (P5, at the start)
>
> "Maybe what could be nice is just like a If I just didn't have to switch windows, but I don't even know if I fully want that really." (P5)

Now, when a study page is opened through the local server (`harness serve`), selecting a word, sentence or equation of up to 600 characters brings up an "Ask about …" button. One model call answers the question. It gets the highlighted text, the paragraphs around it and their heading, the concept card the text is in (if any), a matching glossary entry, and the last six turns of this page's chat. The panel docks in a corner so the reader keeps their place, and the chat is saved per page in the browser.

To try it, we asked the kind of "tell me if I'm right" question P1 asks. We highlighted the card's sentence "Softmax of scores that far apart is almost one-hot…" and asked: *"Tell me if I'm right: dividing by sqrt(d_k) is only there to keep the softmax from saturating when d_k is large?"* The answer took 8.5 s and cost $0.34. It opened with "Mostly yes, but the full picture is slightly broader", reused the card's own worked example (softmax(2, 0, 1) = (0.665, 0.090, 0.245) becomes (0.506, 0.186, 0.307) after scaling), pointed to the card's Misconceptions note and named the assumption the argument depends on.

![The ask panel: a highlighted sentence from concept card 1, the question, and an answer that uses the card's numbers and notation](img/ask-answer.png)

*Highlight-and-ask answering a "tell me if I'm right" from inside the concept card.*

Every question also goes into a local journal that's never committed: the time, the heading and block it came from, the highlighted text, the question, the answer and the model. That covers some of the fields on M2's observation sheet, and it's a start on the interaction log M2 planned for Phase 2.

### 5.2 The same idea in another form: the concept map

P1 asked for the method as Python, as an algorithm and as a pipeline, because papers rarely spell out "after one, two comes, three comes". P5 wanted simple examples.

V1 adds an interactive concept map (opt-in, one extra agent at Standard and Deep depth). It shows the paper's ideas as nodes and their relationships as arrows, and clicking an arrow explains how the two ideas connect. V0 already had two related blocks: the walkthrough, which runs one example through the whole method, and the formal blocks, which give an AI paper's procedure as pseudocode.

On the Attention page the map has 10 concepts and 14 relationships, from "The recurrence bottleneck" down to "WMT'14 state of the art".

![The concept map of the Attention paper: a reading paragraph, a legend and the ideas as connected nodes](img/concept-map.png)

*The concept map, with the paper's ideas as nodes and their relationships as arrows.*

![Pseudocode for scaled dot-product attention](img/pseudocode.png)

*Concept card 1 gives scaled dot-product attention as a three-line loop: score each key, softmax the row, average the values.*

### 5.3 A summary the reader controls: block switches

P2 holds summaries back because a summary can end up replacing the reading:

> "I think I get easily sidetracked and then I think Oh, I already got everything I needed anyways." (P2)
>
> "especially if I found something in the summary that I was missing from my own notes, then I will go back and double-check and things like that." (P2)

The TL;DR still comes in three levels (Explain like I'm 12, Student, Expert), but now the reader can turn it off. The upload panel lists every block with a switch and a short (i) explanation, next to the depth choice (Quick, Standard, Deep). A reader can hide the TL;DR, or any other block, when the page is made, or later with `harness render --hide tldr`, and bring it back with `--show` without regenerating anything. The choice is saved for that page, and every later render and check respects it. The recall deck and concept map switches work differently: they decide whether their agent runs at all.

![The upload panel: depth choices and a switch with an explanation for each block](img/upload-switches.png)

*The upload panel: depth, plus a switch for every block the page can show.*

![The top of the study page: the contents rail, the paper's facts and the TL;DR with its three level tabs](img/tldr-levels.png)

*The TL;DR at three levels. A reader like P2 can switch it off.*

### 5.4 Answers you can trace: anchors, verification notes and an ask that stays on the page

P3 had seen AI make up references, so they cross-checked everything:

> "AI assistance sometimes tends to hallucinate like it generates some of the references that was not actually mentioned in the paper or the paper actually didn't do something like that." (P3)
>
> "Like for the hallucination part, it can also always mention a list of the resources it looked through because sometimes it doesn't and sometimes it doesn't like give the link." (P3)

In V1 the ask role is told to stay on the page, to say so when it goes beyond it (*"The paper does not say this, but …"*), and never to make up page content, citations, numbers or results. On the page itself, each concept card already names the page and section it comes from (plus the equation, table or figure when there is one), and the verification notes list what couldn't be confirmed. No independent checker ran on this Quick page, so the notes are the writer agent's own flags.

For example, card 1 carries "↗ p.4 · §3.2.1 · eq. 1, footnote 4". The verification notes point out that the abstract and Table 2 give 41.8 BLEU on English to French while §6.1 says 41.0, and they say which number the page uses.

![Concept card 1 with its source anchor at the top right, then the intuition and the formal statement](img/concept-card.png)

*A concept card and its source anchor.*

![Verification notes listing what could not be confirmed](img/verification-notes.png)

*The verification notes print what the checks couldn't confirm right on the page.*

### 5.5 Explanations that fit the reader: short, layered answers

Answers were long and generic (P2, P5), and readers had to explain their background in every prompt (P1, P5).

Ask answers now open with the answer in one or two sentences and stay within 60 to 200 words unless the question needs more, using the page's own notation. On the page, each idea comes in layers a reader can stop at: the three-level TL;DR, then a card's intuition, formal statement, worked example and misconceptions.

The √d_k answer in 5.1 is an example. It opens with a one-line verdict, gives two refinements in the card's own symbols and numbers, and ends with the one caveat a reader is most likely to miss.

### 5.6 Control over context: one chat per page, remembered choices

Readers wanted a say in what the AI draws on:

> "I had to prompt it every time. Like don't take any other context or any other thing that I have mentioned before" (P3, from M3)
>
> "Okay, so now that I know all this, what I generally do is, before I go and ask this paper, I will create a fork of this." (P1) … "because I know this content stuff would have gotten contaminated" (P1)
>
> "going through all the… Works that may have cited this paper, like, say, like… Seeing. How much does our paper make sense?" (P6)

Each page now has its own ask chat, stored under the page's path, so a question only carries that page's last six turns and nothing from other papers. The Clear button starts the chat over in the browser (the local journal keeps the earlier questions). Block switches remember which blocks a page shows. At Standard depth the lineage also lists later work that built on the paper, each entry checked by web search. If the search can't confirm an entry, it stays on the page marked "verify".

### 5.7 Needs V0 already met

Some of what we saw didn't need a change, because the V0 page already does it ([M3, section 5](M3-data-and-initial-analysis.md#5-what-the-data-means-for-learner-research)).

- Tracing earlier work (P1, and P5's "Providing really brief descriptions of prior work."). The lineage lists predecessors from the paper's own references, each with year, authors, reference number, a confidence and one line on how this paper relates to it. For example: "1997 Long short-term memory · Hochreiter, Schmidhuber · HIGH · ref [13]", then "→ this paper: The Transformer removes recurrence entirely; LSTMs are the incumbent it is measured against (§1)."
- Refreshing forgotten concepts (P3's decoding terms). Before you read gives each prerequisite a refresher worked in numbers. The softmax refresher shows softmax(8, 0, 4) = (0.982, 0.000, 0.018), which is nearly one-hot, and that's why the paper divides the scores by √d_k.
- Checking your own reading without a chatbot (P1, P2). The page has self-check questions with hidden answers, plus the active recall deck from [M2](M2-evidence-and-study-design.md#32-the-recall-follow-up-and-the-active-recall-deck).

![An active recall card with its answer revealed, the "Taught in: Walkthrough" link and the Missed, Hard and Got it grades](img/recall-card.png)

*The recall deck mid-practice. The reader commits to an answer before seeing it.*

### 5.8 Not built yet: adapting to the reading goal

People read for different reasons, and the same answer doesn't serve all of them.

> "My intent here is to understand what the benchmark is about, so I'll probably focus there, actually." (P6)
>
> "Explain the pre-training and fine-tuning steps of the paper as well. I have an idea about how they proceeded with the corrupted dataset to train the models. I want to adopt a similar workflow for fine-tuning models after generating a corrupted transcript or updated training dataset." (P3, typed prompt)
>
> "when it comes to an LLM, I find that it sometimes misses the things that I find interesting from the paper because it doesn't know what I'm actually looking for." (P2)

Right now nothing in the app asks for or uses a reading goal, so every reader gets the same emphasis. Results, decoded and Limitations give a reader like P6 the evidence and caveats to judge fit for themselves, but the page doesn't give a verdict.

![Limitations, each with a "Later work" note](img/limitations.png)

*Limitations on the Attention page. The first one reads "Compute and memory grow quadratically with sequence length", with a note on what the paper itself proposes next.*

## 6. Traceability: evidence to change to code

| Evidence | Change in Learner Research | Where in the code | Still missing |
|---|---|---|---|
| M2: coding-scheme triggers (term, concept, equation, result, figure, context, hard language) | A page block for each trigger (V0) | `harness/templates/paper.html` | The page is fixed when generated and the same for every reader |
| M2: recall follow-up, 3 to 7 days | Active recall deck: cards come back after 1, 3, 7, 21 days; Anki and CSV export | `harness/assets/app.js` (`RECALL_DAYS`), `harness/recall.py` | Progress stays in one browser, so it can't feed a follow-up measure |
| M3 P1, M4 P5: asked from the paper, kept reading | Highlight-and-ask, answered from the page, in a docked panel | `harness/ask.py`, `harness/assets/app.js` (`setupAsk`) | One question at a time; no notice if an answer arrives while the panel is closed |
| M3 P1, M4 P1, P3, P5: code, pipeline, examples | Concept map; walkthrough; pseudocode in AI papers' formal blocks | `harness/graph.py`, `harness/agents/mapper.md`, `harness/prompts/content-format.md` | The form depends on the paper's domain, and the reader can't choose it |
| M3 P2: summary as a check after reading | Block switches; the TL;DR can be hidden | `harness/prefs.py`, `harness/templates/site.html` | The TL;DR still shows first by default |
| M3 P3, M4 need 2: sources | Source anchors on every card; verification notes; ask flags anything beyond the page | `harness/templates/paper.html`, `harness/templates/partials/macros.html`, `harness/agents/asker.md` | Ask answers don't cite the card they drew on |
| M4 need 1 (P1, P5): depth that fits | Answers of 60 to 200 words in the page's notation; layered cards | `harness/agents/asker.md`, `harness/agents/explainer.md` | The app never asks what the reader already knows |
| M3 P3, M4 need 3: defaults and context | Block choices saved per page; one ask chat per page | `harness/prefs.py`, `harness/assets/app.js` | No default answer style such as "no code"; no way to fork a side question |
| M4 P6: later work citing the paper | Lineage successors checked by web search at Standard depth; unconfirmed ones marked "verify" | `harness/agents/historian.md` | Empty at Quick depth, by design |
| M3 P1: earlier work | Lineage with reference numbers and confidence (V0) | `harness/agents/historian.md`, `harness/pipelines/paper.py` | No single "main predecessor"; ask can't read a cited paper |
| M3 P3: refresh forgotten concepts | Before you read, with refreshers in numbers (V0) | `harness/templates/paper.html` | Prerequisites are picked once for everyone, whatever this reader forgot |
| M4 need 4 (P3, P6): the reading goal | Not built | None | The whole need |
| M4 P6: dry-run the paper's released code | Not built; `recompute` reruns only the page's own worked examples | `harness/recompute.py` | The whole need |

## 7. Limitations and other explanations

- 37 episodes from five participants, several per person, show patterns in a small group. They don't represent all graduate students.
- All participants were grad students already used to papers and AI tools. Undergrads, people who don't use AI, and other fields may look different.
- Participants chose their own papers. Findings may differ for a paper outside their field or one we assign.
- Think-aloud and screen recording may push readers to explain their choices more than usual. One researcher observed each session, and we can't rule out social desirability. P5: *"having somebody watch you, like, Read a paper definitely makes you want to do better."* We haven't yet looked at whether recruiting classmates changed AI use or think-aloud.
- The coding is preliminary: we're still refining the categories, and we haven't formally compared our coding with each other yet.
- Other explanations fit some of the findings. Readers may have used AI because it was the fastest resource, not because they preferred it for understanding. The read, ask, go back pattern may come from the think-aloud setup and the time limit. How much readers checked answers may depend on how much they already trusted a particular tool.
- We can't say whether AI improves comprehension, recall, reading speed or confidence compared with reading alone.
- We haven't tested any of the implications. The V1 changes in section 5 follow from the findings, but nobody has evaluated them with participants yet.
