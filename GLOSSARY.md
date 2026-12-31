# ResumeBuilder

A personal tool for tailoring resumes: one complete record of a career, from which a targeted resume is drawn for each job applied to.

## Language

**Career Record**:
The complete, untailored account of everything the user has done, from which every **Resume** is drawn.
_Avoid_: Master resume, profile, experience bank

**Import**:
Building a draft **Career Record** by extracting it from an existing resume or CV, which the user reviews before accepting. Only fills an empty **Career Record**, except in the demo, where the sample Import adds to the one already there.
_Avoid_: Upload, parse, onboarding

**Career Interview**:
A guided conversation that adds to the **Career Record** one **Section** or **Position** at a time, from the user's answers.
_Avoid_: Grilling, questionnaire, wizard

**Job Posting**:
A specific opening the user is applying for, including its pasted description. Belongs to exactly one **Resume**.
_Avoid_: Job, listing, opportunity

**Resume**:
A document built from a selection of the **Career Record**, tailored to at most one **Job Posting**. It keeps its own frozen copy of everything it includes: later edits to the **Career Record** never change it silently, and its own rewordings flow back only when the user explicitly saves them back.
_Avoid_: CV, version, draft

**Position**:
A single job, project or course of study in the **Career Record**, with its title and dates, and its organization when it has one (a personal project may not).
_Avoid_: Job, role, entry, experience

**Section**:
A heading that groups **Positions** on a **Resume**, such as Experience, Education or Projects. Every **Position** belongs to exactly one Section; the user can add their own.
_Avoid_: Category, group, heading

**Summary**:
A short opening paragraph on a **Resume**, written for that **Resume** and starting from a default kept in the **Career Record**.
_Avoid_: Objective, profile, about

**Highlight**:
One achievement under a **Position**, shown as a bullet point. A **Resume** includes a chosen subset of a **Position**'s Highlights, possibly reworded for that **Resume**.
_Avoid_: Bullet, accomplishment, duty

**Match**:
The AI suggesting, for a **Resume**'s **Job Posting**, which **Positions**, **Highlights** and **Skills** to include, each with a reason. Nothing is included until the user accepts it.
_Avoid_: Auto-tailor, recommend

**Reword**:
The AI suggesting a rephrasing of one included **Highlight** in the **Job Posting**'s language, adding no facts. The user accepts, edits or rejects it; an accepted suggestion becomes that **Resume**'s rewording, the same as one typed by hand.
_Avoid_: Rewrite, improve, polish

**Preview**:
An on-screen approximation of how a **Resume** will look, shown while the user tailors it. The downloaded document is the real output; the Preview only approximates it.
_Avoid_: Render, mockup

**Skill**:
A named ability or tool (such as Python or SQL) in the **Career Record**, belonging to one **Skill Group** and chosen for each **Resume** independently of **Positions**.
_Avoid_: Competency, keyword, tag

**Skill Group**:
A named cluster of **Skills** shown together on a **Resume**, such as Languages or Tools.
_Avoid_: Skill category, skill section
