# Milestone 3: Data and initial analysis

Due 8 November 2026. Participants: P1, P2, P3. App: Learner Research V0, which we compared against the data.

Back to [all milestones](README.md). Previous: [M2: Evidence and study design](M2-evidence-and-study-design.md).

In M3 we ran the first sessions and took a first pass at the data. Three PhD students each read a paper they'd picked for about 30 minutes, thinking aloud and using their own AI tools, and then talked to us about it. Section 5 sorts what we saw into needs the V0 page already meets and pain points it misses. We plan to work on those pain points in M4.

Participants appear only by study ID.

- [1. What changed from the M2 plan](#1-what-changed-from-the-m2-plan)
- [2. The data we collected](#2-the-data-we-collected)
- [3. How each participant read](#3-how-each-participant-read)
- [4. Patterns across the three sessions](#4-patterns-across-the-three-sessions)
- [5. What the data means for Learner Research](#5-what-the-data-means-for-learner-research)
- [6. Checking V0's assumptions](#6-checking-v0s-assumptions)
- [7. Limits of this first pass](#7-limits-of-this-first-pass)

## 1. What changed from the M2 plan

- M2 planned two one-hour sessions per participant, one with a familiar-topic paper and one with an unfamiliar-topic paper. Reviewers pointed out that "familiar" is hard to define the same way for everyone, and getting unpaid participants to come to two sessions was hard. So each participant did one session with a paper they wanted to read. A side benefit is that we get to see how people look for help with a paper they picked themselves.
- To keep the session short, we swapped the warm-up on an unrelated paper for brief spoken instructions.
- One researcher observed each session instead of two, because of researcher availability.
- We shortened the interview to a subset of questions from each part of the M2 script, focusing on what participants did while reading and how and why they looked for help.

## 2. The data we collected

| | |
|---|---|
| Participants | 3 PhD students in computer science (two in their second year, one in their first), recruited through a course and a lab |
| Per participant | A screening survey, the pre-session questionnaire, a screen and audio recording of about an hour, a transcript, and interview notes |
| AI use for reading papers | Two "often", one "sometimes" |
| AI tools they use | ChatGPT (3 of 3), Claude (2 of 3), NotebookLM (2 of 3) |
| What they use AI for when reading | Explaining or clarifying hard concepts (3 of 3), summarising a paper (2 of 3) |
| A second session? | Two yes, one maybe |

Pre-session familiarity, on M2's 1 to 7 scale:

| | Research area | Paper's topic | Paper's methods | Seen the paper before? |
|---|---|---|---|---|
| P1 | 7 | 6 | 2 | Title or abstract |
| P2 | 5 | 5 | 5 | No |
| P3 | 7 | 4 | 3 | Title or abstract |

P1 knew the area well but rated the paper's methods a 2. That fits how they used AI: they asked for code and a pipeline, and skipped the maths section once AI had summarised it.

## 3. How each participant read

### P1: AI as a second reader working next to them

P1 uploaded the paper to their AI tool before reading and kept that one chat for follow-ups. They matched the model to the job: the most capable setting for whole-paper summaries and code, a medium one for quick questions.

> "Codecs are used for two activities. One is for huge summaries and when I, that is on extra high mode. When I go to the medium mode, it's more of interactive stuff that I want immediate answers to that I don't understand and I want right now."
> (P1, interview; "Codecs" is the transcript's spelling of Codex)

They read line by line, jotted unknown terms down on paper, and kept reading while the AI worked:

> "When I use the browser, I'm just thinking about what to read next or what I don't understand that comes over here."

They used AI to track down the paper this work builds on and to cut the reference list down:

> "I was able to quickly figure out that this paper is based on another paper. And finding that paper out was easier."
>
> "This would have taken me at least three, 4 hours to figure out before."
>
> "So this time AI told me what references were actually necessary for me. I can't look at 93 references."

P1 called themselves not a math person. They asked for the method as Python, as an algorithm and as a pipeline diagram, in plain text so it came back fast:

> "So I particularly ask for ASCII because that is faster because the text will get that."

AI also changed what they read. Once it had told them what the maths section did, they skipped it:

> "This entire math part would have taken me at least.1 1/2 hours easily for me to just sit and figure out what he has done. But now AI just told me what it is, so I won't even read all that because I know it is just theoretical novelty."

They'd tried NotebookLM, which answers only from the papers you upload, but dropped it because it forgot everything between visits:

> "However, it did not have a history mechanism. So next time you log off and log into it, the papers would be gone, the chat would be gone, everything would be gone."

### P2: read first, ask after

P2 read the main parts of the paper and took notes before opening any AI. That's a habit they changed on purpose:

> "I've been trying to use, you know, LLMs as less of a crutch when it comes to reading. So I try to read the main parts of a paper first, and then if I finish reading the paper and I still don't think I can understand it, then I go and ask an LLM for clarification questions"
>
> "I felt like I was getting sloppy and I was just giving the paper to an LLM to kind of summarize or stuff."

The risk, as they put it, is that the summary ends up replacing the reading:

> "I think I get easily sidetracked and then I think Oh, I already got everything I needed anyways. Like, why do I need to read the paper? And I think that's a bad habit."

When a definition confused them, they marked it, moved on, and asked about it after the first pass:

> "The definitions of the external and internal representation is confusing." (think-aloud)
>
> "And so I put a little note in my note. I put like a little question mark in my notes so that I could use ChatGPT to kind of get clarifications about that."

Another confusion cleared up just by reading on, with no help at all:

> "I was a little bit confused about this Figure 4 because I wasn't so sure what human meant. But when I read further, Um, I found like it was like actual human conversations."

They used the AI summary only as a check against their own notes, and found that a summary can miss what a particular reader cares about:

> "I used the summary as like, um, almost like a check for myself. Like I read through the paper, I'm taking the notes, and then I'm like, okay, let me see if I missed anything from the paper that I might have glanced over."
>
> "But when it comes to an LLM, I find that it sometimes misses the things that I find interesting from the paper because it doesn't know what I'm actually looking for."

Their interest shifted during the session, from evaluation metrics to how the authors designed their human-evaluation questionnaire:

> "I think instead of just thinking about specific metrics, this paper also gave me a lot of good insights on building a questionnaire to ask actual humans, because that's also a very hard question."

A concrete example helped. Long answers got in the way:

> "instead of just giving like a definition like the paper did, it was good to see something concrete."
>
> "Currently, like, if I ask something to, like, ChatGPT, it's very long-winded. Um, And there's a lot of text I wish It would be a little bit shorter, um, maybe a little bit more straight to the point so that I don't have to read so much."

### P3: a clear goal, and every answer bent toward it

P3 read a paper for their own research project and knew what they wanted out of it:

> "So what I want to take away from this paper is what their methodology is, because I want to adapt some parts, if it's relevant to my work." (pre-session)
>
> "Yeah, I'm just rereading the abstract right now so that I can figure out which sections and which part I'm going to go to." (think-aloud)

They went to Claude three times: to understand an API the paper used, to get the paper's training workflow, and to refresh two terms they'd known once and forgotten.

> "Okay, I plan to adopt something like this, so I'm gonna go to Claude first, to see what this API is actually used for, and how I can use it for my project."
>
> "I need to look this up again because I forgot exactly what LM decoding versus greedy decoding was."

Their prompts included instructions to keep the answer on track. The first answer came back with code they didn't want, so the next prompt said so:

> "No need to give me the coding details; I just need to know how I can use the API." (typed prompt)
>
> "I'm just gonna add an extra line here that it doesn't take any other context from my other chats, so I hope that's okay." (think-aloud)

In the interview they asked for this to be a setting, so they wouldn't have to type it every time:

> "I had to prompt it every time. Like don't take any other context or any other thing that I have mentioned before because from my experience I have seen that sometimes I work on multiple projects at the same time and maybe I have different chat sessions with the same AI tool and when I'm prompting it."
>
> "Like it can have some predefined option like I don't want any other context to be included in this session or maybe I'm not looking for any coding reference or so don't generate any code right away or maybe some options."

P3 found AI quick for a first overview but unreliable on details and references, so they checked it against other tools and the official documentation:

> "AI assistance sometimes tends to hallucinate like it generates some of the references that was not actually mentioned in the paper or the paper actually didn't do something like that."
>
> "Or sometimes maybe what I do is I use two AI tools simultaneously, maybe Claude and GPT, or maybe NotebookLM and Claude. And to see if they like agree on what they're saying."
>
> "Like for the hallucination part, it can also always mention a list of the resources it looked through because sometimes it doesn't and sometimes it doesn't like give the link."

## 4. Patterns across the three sessions

| Pattern | Who | Evidence |
|---|---|---|
| AI explains and clarifies hard material | P1, P2, P3 | All three name it as their main use of AI. P2's repetition question, P3's API and workflow questions |
| AI runs next to the reading | P1, P2, P3 | P1 keeps reading while the AI works; P2 asks only after a first pass; P3 goes from Claude to the API docs and back to the paper |
| Readers ask for the same idea in another form | P1, P2 | P1: Python, an algorithm, an ASCII pipeline. P2: "something concrete" instead of a definition |
| Readers use AI to check their own reading | P1, P2 | P1 checks their understanding after sections; P2 uses the summary "almost like a check for myself" |
| Readers want to know where an answer came from | P3 | Made-up references; a wish for "a list of the resources it looked through" |
| Readers repeat the same instructions | P3 | Adds "No need to give me the coding details" and "doesn't take any other context from my other chats" to prompts, and has to "prompt it every time"; asks for default options |
| The reading goal decides what help is useful | P2, P3 | P2's interest moves to questionnaire design; P3 wants the method for their own project |
| Some confusion clears up by reading on | P2 | The Figure 4 "human" label. A log of AI prompts alone would miss this |
| Answers are too long | P2 | "very long-winded" |
| Readers trace earlier work | P1 | Finds the base paper and cuts 93 references down to a few |

All three said the session was close to how they normally read.

## 5. What the data means for Learner Research

We compared each pattern with the V0 study page. The page already met some of the needs. The rest are pain points it does nothing about, and those are the candidate changes for M4.

| Pain point in the data | What the V0 page offers | Gap, and the candidate change |
|---|---|---|
| Help without leaving the paper. P1 works across several windows at once; P3 switches to a Claude window for each question | Everything is on the page, but only what was written before the reader showed up | No way to ask a new question on the page. *Candidate: ask about any passage from the page itself* |
| The same idea in another form. P1 wants code and a pipeline; P2 wants an example | Each concept card has a worked example in numbers; AI papers get the procedure as pseudocode; a walkthrough runs one example through the whole method | Partly met. Nothing shows how the ideas fit together as a pipeline. *Candidate: a map of the ideas and how they connect* |
| A summary used as a check after reading. P2 holds summaries back so they don't replace the reading | The TL;DR, at three levels, is at the top of the page | The reader can't hide it. *Candidate: let the reader switch blocks off and remember the choice* |
| Sources for every answer. P3 checks AI against other tools | Every concept card names the page, section and equation it comes from; verification notes list what couldn't be confirmed | Met on the page. *Any new answer has to follow the same rule* |
| No more repeating instructions. P3 types the same constraints every time | Nothing the reader can set | *Candidate: per-page choices the app remembers, and answers that are short and stay on the page by default* |
| Short answers. P2 | Cards have a word budget | *New answers need one too* |
| Refresh what you forgot. P3's decoding terms | Before you read: each prerequisite with a refresher worked in numbers | Met, for the prerequisites picked when the page is made |
| Trace earlier work. P1's base paper | Lineage from the paper's own references, with reference numbers and a confidence for each | Met. It doesn't single out one "main" predecessor |
| Help shaped by the reading goal. P2, P3 | Nothing; every reader gets the same page | *Open. We'll come back to it with more participants in M4* |

Here are the needs V0 already met:

![Before you read: prerequisite cards on matrix multiplication and softmax, each with a short refresher](img/before-you-read.png)

*Before you read on the* Attention Is All You Need *page. Each prerequisite comes with a refresher worked in numbers, the kind of reminder P3 went to Claude for.*

![Lineage entries, each with year, authors, a confidence badge, the paper's reference number and one line on how this paper relates to it](img/lineage-entries.png)

*The lineage lists earlier work from the paper's own reference list, with reference numbers, so a reader like P1 can find the base paper without searching.*

![Pseudocode for scaled dot-product attention inside a concept card](img/pseudocode.png)

*A concept card gives the procedure as pseudocode, which is the form P1 asked for.*

![The walkthrough block, running one example through the whole method](img/walkthrough.png)

*The walkthrough runs one small example through the whole method, step by step.*

## 6. Checking V0's assumptions

M2 listed six assumptions behind V0 ([M2, section 4](M2-evidence-and-study-design.md#4-v0s-assumptions-to-check-in-the-sessions)). Here's where they stand after three sessions:

| Assumption | So far | Evidence |
|---|---|---|
| 1. Most help can be written before reading | Partly held | P3's decoding question and P1's search for the base paper are the kind of help a page can prepare (refreshers, lineage). P3's API question and P2's shifted interest came up in the moment |
| 2. One page fits every reader | Broke | P2 and P3 wanted different things from their papers, and P2 says a generic summary "doesn't know what I'm actually looking for" |
| 3. Showing where a claim comes from is enough for trust | Held, and goes further | P3 wants the same for every AI answer, not just the page |
| 4. A summary first helps readers in | Broke for P2 | P2 reads first and uses the summary afterwards, as a check |
| 5. Readers test themselves rather than ask a tool | Broke | P1 and P2 asked AI to confirm their reading |
| 6. Earlier work matters to readers | Held | P1 traced the base paper and cut 93 references down |

## 7. Limits of this first pass

- We had three participants, all CS PhD students who already use AI. These are individual accounts, and we can't generalise from them.
- The analysis is based on the observer's notes and the questionnaires. We haven't coded the transcripts into help-seeking episodes yet.
- One researcher observed each session and also ran the interview.
- Part of P1's reading session is missing from the transcript, so most of the P1 evidence comes from the interview.
