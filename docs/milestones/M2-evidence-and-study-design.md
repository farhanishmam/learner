# Milestone 2: Evidence and study design

Due 1 October 2026. The study looks at how graduate students seek help while reading research papers. The app at this point is Learner Research version 0 (V0).

Back to [all milestones](README.md).

M2 is where we designed the study. We picked the evidence that would answer our questions and decided how we'd collect it and analyse it. We also worked out where each part of the study connects to Learner Research, the app that turns a research paper into an offline study page. We haven't observed anyone yet, so there's no participant data in this milestone. What it gives us is a fixed list of things to look for in the sessions (M3) and a list of V0 assumptions to check against what we see (M4).

- [1. What changed since M1](#1-what-changed-since-m1)
- [2. The study at a glance](#2-the-study-at-a-glance)
- [3. How the study connects to Learner Research](#3-how-the-study-connects-to-learner-research)
- [4. V0's assumptions, to check in the sessions](#4-v0s-assumptions-to-check-in-the-sessions)
- [5. Limits on what we can claim](#5-limits-on-what-we-can-claim)

## 1. What changed since M1

- We split the single 75-minute session into two one-hour sessions so people wouldn't get worn out. Each one pairs think-aloud reading with a semi-structured interview right after, and we record the whole thing (screen and audio).
- We added a familiarisation stage. Before reading, participants hear what we'll record (screen, audio, AI chats), as the IRB protocol sets out, and practise thinking aloud. This also helps with informed consent.
- We kept think-aloud. Readers forget short help-seeking moments, or never notice them in the first place, and we wanted to catch them as they happen.
- Paper selection is now a hybrid. Each participant suggests two or three papers from their own area (the familiar paper) and some from a different CS track they're interested in (the unfamiliar paper). We pick one from each set, and participants rate how familiar they are with each topic before reading.

## 2. The study at a glance

| | Plan |
|---|---|
| Participants | About 8 to 10 master's and PhD students in computing who already use AI when they read |
| Phase 1 (formative) | Two sessions of about 60 minutes: one paper on a familiar topic and one on an unfamiliar topic, in counterbalanced order. Each session has a short setup, 30 to 40 minutes of think-aloud reading with the participant's own tools, and then a semi-structured interview |
| Recorded | The reading and AI windows, the think-aloud audio, the interview and the familiarity ratings |
| Follow-up | Three days to a week later, participants recall the main points of what they read. This part is exploratory, since we expect some people to drop out |
| Tools | We don't tell participants how to use AI. Phase 1 watches their own practice, with no custom system |
| Phase 2 (evaluation) | Use the Phase 1 findings to revise V0 into V1. Returning and new participants read with V1, then do a short interview and the System Usability Scale. Interaction logs capture feature use and time spent |

### The unit of analysis: a help-seeking episode

We define an episode as a trigger moment in which a reader runs into a question, confusion or barrier and responds by going back to the paper, using an outside tool (search or an AI assistant), or deciding to move on. For each one we need the trigger, the reader's goal, the resource or prompt they used, the help they got, and what they did with it.

### The coding scheme

| Field | What we ask | Examples |
|---|---|---|
| Trigger | What prompted the participant to seek help? | An unfamiliar concept, term, method, equation, result or figure; uncertainty about the paper's wider context; language too hard to follow |
| Goal | What were they trying to do? | Understand a concept, get background, summarise a section, interpret a result, check their understanding, decide which parts matter |
| Strategy | What did they do? | Reread, look at a figure or reference, search the web, ask an AI assistant, move on |
| Prompt | When they used a tool, what did they ask or search for? | The text of the query |
| Use of help | What did they get, and what did they do with it? | Accept it and keep reading, rephrase the question, check it against the paper, ignore it, change their reading |
| Outcome | Did it help? | Clarified, partly helped, raised new questions, replaced reading that part of the paper |

We'll draft the scheme on the first recordings and refine it during the pilots. At least two of us will code a subset independently, go through the disagreements and refine the codebook before coding the rest.

## 3. How the study connects to Learner Research

Our analysis plan ends with the app. We'll connect the help-seeking episodes and interview themes back to the design of the reading tool, looking for recurring needs it doesn't support, places where existing tools worked well or badly, and features that could help readers without replacing the reading. That's also one of the study's strengths: with V0's assumptions written down next to the episodes we observe, we'll be able to say directly where our assumptions as designers hold and where they break.

So we went through the study piece by piece and wrote down where each piece connects to the app.

### 3.1 Each trigger and goal in the coding scheme has a V0 block

V0 builds the whole page before anyone reads it. The assumption is that most of the help a reader goes looking for can be written ahead of time and put where the question comes up. We checked that against the coding scheme (one row per trigger and most of the goals) and noted what we wanted the sessions to tell us about each one.

| Trigger or goal | Where the V0 page answers it | What we want the sessions to show |
|---|---|---|
| Unfamiliar term | Glossary | Do readers look a term up on the page, or leave for a search or a chat? |
| Unfamiliar concept or method | One concept card per idea: intuition, formal statement, a worked example, misconceptions | Is a prepared card enough, or do readers want the idea in another form? |
| An equation | The formal block, in the paper's notation, with a worked example in real numbers | Do numbers help more than a restated equation? |
| A result to interpret | Results, decoded: the claim, its evidence, how to read it, what to be sceptical of | Do readers take the paper's numbers at face value, or check them somewhere else? |
| A figure | Figures cropped from the PDF with their page number, placed beside the concept they show | What do readers ask about figures? |
| The paper's wider context | Lineage: the work the paper builds on, each entry with its reference number and a confidence badge | Do readers trace earlier work, and how? |
| Background the paper assumes | Before you read: each prerequisite with a short refresher | Which background have readers forgotten? |
| Language too hard to follow | TL;DR at three levels: Explain like I'm 12, Student, Expert | Do readers want a summary before reading, after, or not at all? |
| Deciding which parts matter | Big picture and the contents rail beside the page | How do readers decide what to skip? |
| Checking their own understanding | Self-check questions with hidden answers | Do readers test themselves, or ask a tool to confirm their reading? |

The page is fixed when it's generated, and every reader gets the same one. So the first thing the sessions would test is whether readers' questions fit blocks written in advance, or come up in the moment in forms the page can't predict.

![A V0 concept card: the title, a source anchor with page and section, and the intuition, followed by an analogy](../concept-card.png)

*A V0 concept card (from an earlier study page). The arrow line under the summary is the source anchor, which gives the pages and sections the card is drawn from.*

![V0 lineage block listing earlier work](../lineage.png)

*The V0 lineage: the work the paper builds on, taken from its own reference list.*

![V0 self-check questions with hidden answers](../self-check.png)

*Self-check questions. The answers stay hidden until the reader asks for them.*

### 3.2 The recall follow-up and the active recall deck

Our follow-up asks participants to recall the main points three days to a week after the session, so we can explore whether the help-seeking strategies we see during reading relate to longer-term comprehension and retention. While designing it, we gave the page the same kind of check: an active recall deck of retrieval prompts. Each card has a short answer the reader can check and a link back to where the idea is taught.

The schedule follows the follow-up window. Every time a card is answered right, the gap before it comes back grows from 1 day to 3, 7 and then 21 days. A reader who first practises on the day they read sees the card again on days 1, 4 and 11, so the day-4 review falls inside the study's three-to-seven-day window. A missed card comes back straight away. The deck also exports to Anki and CSV.

![The active recall deck: a fill-in card with its answer, the "Taught in: Walkthrough" link and the Missed, Hard and Got it grades](../recall.png)

*The deck on the* Attention Is All You Need *page. The reader commits to an answer before seeing it, and the grade decides when the card comes back.*

Deck progress lives in the reader's browser, though, so the deck can't report anything back to a study. If Phase 2 wants to use it as the follow-up measure, we'll need a way to export a participant's results.

### 3.3 The pre-session questionnaire and the reader's goal

Before each paper, the questionnaire asks how familiar the reader is with the area, the topic and the methods, on a 1 to 7 scale from *"Not at all familiar"* to *"Expert-level (this is my own research area)"*. It also asks about their goal: *"What are you hoping to understand or take away from this paper?"* and *"If you were reading this paper normally, what parts would you probably focus on?"*

V0 asks the reader none of this, so everyone gets the same page. With the questionnaire we can see in the sessions whether readers with different goals and backgrounds ask for different help. If they do, the app would need to ask the same two questions.

### 3.4 The observation sheet and what a Phase 2 log should record

In Phase 2, interaction logs will capture feature use and time spent. V0 records the agent calls that build a page, but nothing the reader does. We went through the observation sheet to see which fields an app could record on its own:

| Observation sheet field | Could the app record it? |
|---|---|
| Time | Yes, for any event on the page |
| Paper location (section, figure, equation) | Yes, since the page knows which block the reader is in |
| Trigger | Only if the reader says it or selects the text that caused it |
| Participant statement | No, that stays in the think-aloud recording |
| Strategy (reread, search, AI, reference, skip) | Only for actions on the page |
| Prompt or query | Yes, for questions asked inside the app |
| Resource used (paper, AI, web, citation) | Only for resources on the page |
| Immediate response | Partly |
| Follow-up behaviour (kept reading, checked, rephrased, gave up) | Partly, for example whether the reader goes back to the source block |

### 3.5 Ethics and data minimisation carry over to the app

We've committed to recording only the windows we need, giving participants study IDs, removing identifying details from transcripts and quotes, and letting participants pause, leave content out or withdraw. The app already follows the same rule for its own readers. The study page is static HTML that works offline. Recall progress and revealed answers stay in the reader's browser. The local server listens on 127.0.0.1 by default, and working files go in a `work/` folder that's never committed.

There's one catch for Phase 2 consent: generating a page sends the paper's text to the model provider named in `learner.toml`, and the consent form has to say so.

### 3.6 Interview Part 7 as a design probe

Part 7 of the interview moves from what readers did to what they want. Three of its questions test V0's approach head-on:

- *"What kinds of help would you want a reading assistant to provide automatically?"*
- *"What kinds of help should it not provide automatically?"*
- *"Are there situations where you would want the system to encourage you to return to the original paper instead of directly giving you an answer?"*

V0 gives help automatically (everything is on the page before reading starts) and points back to the paper on every card. The answers would tell us whether readers want that, or want help only when they ask for it.

### 3.7 Phase 2 turns V0 into V1

| Phase 2 element | What it asks of the app |
|---|---|
| V1 built from the Phase 1 findings | Each change has to trace back to coded episodes, so Phase 2 can test it against the same need |
| System Usability Scale | First-time participants have to be able to make and read a page without help |
| Interaction logs | Feature use and time spent need logging, with a participant ID and a way to opt out |
| Returning participants | Their Phase 1 session is the baseline: how they read and looked for help with their own tools |

## 4. V0's assumptions, to check in the sessions

These are the assumptions built into V0's design. The sessions should show which ones hold up:

1. Most help can be written before reading and placed where the question comes up.
2. One page fits every reader. Readers pick a level (the TL;DR tabs), and the app doesn't ask who they are.
3. Showing where each claim comes from (page, section, equation) is enough for readers to trust it.
4. Reading a summary first helps readers find their way into the paper.
5. Readers check their understanding with the self-check questions and the recall deck rather than by asking a tool.
6. Readers care about earlier work, so the lineage belongs on the page.

## 5. Limits on what we can claim

These limit every claim we'll be able to make in M3 and M4:

- The sample is small and not random. With about ten computing grad students who already use AI, we can describe patterns, but we can't claim statistical differences or generalise to other readers, fields or career stages.
- Thinking aloud and being recorded may change how people behave, and participants may use AI less. Our claims are about behaviour in an observed setting.
- Familiarity is self-rated. The ratings may be noisy, and topic familiarity is only one part of expertise.
- Participants may carry something over from the first session to the second. Counterbalancing spreads that across conditions but can't remove it.
- Thirty to forty minutes on one paper tells us nothing about reading across several days or under a deadline, and the papers participants suggest vary in difficulty.
- People who volunteer may read more carefully, or care more about AI reading tools, than most students.

*Screenshots show Learner Research V0 study pages.*
