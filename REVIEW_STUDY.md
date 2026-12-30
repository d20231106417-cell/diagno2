# Expert review study (teacher judgement vs the AI)

Purpose: answer your supervisor's question, "is the AI correct or not?", using a teacher's own judgement.

## What happens

1. The system holds **40 made-up (synthetic) student profiles**, each with 8 topic scores. No real student is involved.
   The profiles come from a different random seed than the training data, so the model has never seen them.
2. A teacher opens **Expert review**, looks at one profile at a time, and ticks the topics where the student will
   probably score **below 50 in the next assessment**. The teacher **never sees the AI's answer** (blind review).
3. The admin page compares the teacher's answers with (a) the AI and (b) the simple rule "score below 50".

## How to run it

1. Log in as admin (`admin@diagno.my`). On the **Admin** page create a teacher account for the reviewer
   (name, email, password, role Teacher). Do not reuse the demo teacher account for the real study.
2. Give the teacher the link and login. They open **Expert review** and work through the 40 profiles (about 30 minutes).
   It works on a phone. The answers are saved after every profile, and the teacher can go back and change them.
3. When they finish, ask them to press **Download my answers (CSV)** as a backup.
4. Log in as admin, open **Expert review**, and read **Study results**. Press **Export all answers (CSV)** and keep the file.
5. Practise first with your own account, then press **Start over** (it deletes only your answers).
   Results only include reviewers who finished all 40 profiles, so a half-finished practice run does not pollute them.

**Important for the online (Render free) version:** the free service wipes its database whenever it restarts, which
also deletes the teacher's answers. Either run the study **on your laptop** (`run_server.bat`, teacher sits with you), or
run it online in one sitting and **export the CSV immediately**.

## Reading the results

| Number | Meaning |
|---|---|
| Agreement | Share of the 320 topic decisions (40 profiles x 8 topics) where AI and teacher said the same thing |
| Precision | Of the topics the AI flagged, the share the teacher also flagged |
| Recall | Of the topics the teacher flagged, the share the AI also flagged |
| F1 | One number that balances precision and recall |
| Kappa | Agreement corrected for chance. A common rule of thumb (Landis and Koch, 1977): below 0.20 slight, 0.21 to 0.40 fair, 0.41 to 0.60 moderate, 0.61 to 0.80 substantial, above 0.80 almost perfect |

Always look at the **rule** row too. If the AI does not agree with teachers more than the plain "score below 50" rule does,
say so honestly. That is still a valid finding.

With a second teacher who finishes all 40 profiles, the page also shows **Teacher 1 vs Teacher 2**. This tells you how
much teachers disagree with each other, which sets a ceiling for what any AI can match.

## Limits you must state

- The profiles are synthetic. The result says how well the AI agrees with a teacher on realistic score patterns, not how
  it performs in a real classroom.
- One or two teachers is a small panel. The 320 decisions per teacher are not independent (8 per profile).
- "Check against the simulated outcome" uses the same simulation that produced the training data. It shows what the
  model learned, not real-world accuracy.
- A teacher predicting the future from one set of scores is a hard task. Moderate agreement is realistic.

## Suggested report wording (fill in your own numbers)

> Expert review. [N] mathematics teacher(s) judged 40 synthetic student profiles blind to the AI output. The AI agreed
> with the teacher on [X]% of the 320 topic decisions (Cohen's kappa = [K]), compared with [Y]% (kappa = [K2]) for the
> simple rule "score below 50". The AI's precision against the teacher was [P] and recall [R].
