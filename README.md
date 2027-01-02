<a href="https://resume-tailor-z0wo.onrender.com"><img src="docs/banner.gif" alt="Resume Tailor: your resume, cut to fit the job" width="100%"></a>

<h3 align="center">
  <a href="https://resume-tailor-z0wo.onrender.com">Open the live app</a> &nbsp;|&nbsp;
  <a href="#run-it">Run it yourself</a> &nbsp;|&nbsp;
  <a href="#how-it-works">How it works</a>
</h3>

Give it your resume and a photo of a job opening. It scores the match, researches what the company builds, finds which of your projects they would care about, and returns **your own PDF** with the wording and order changed for that job. You approve every change. Then it checks that hiring software can read the file, and writes a cover letter from what's on your resume.

<img src="docs/demo.gif" alt="A job photo is read, the match is scored, the company is researched and the resume is tailored" width="100%">

<sub>The person and the company are made up, and the AI's answers in this recording were written in advance. The scoring, the checks and the PDF editing are the real app. Choose <b>See a sample</b> on the site to look around without a key. The free server sleeps when nobody is using it, so the first visit can take about a minute.</sub>

## Your layout stays yours

The AI never redraws your resume. The app edits the text inside your own PDF or Word file, so the fonts, colours, lines and links stay where they were. Here the most relevant project moved to the top, the skills changed order, and the summary and one project line were reworded. The highlights are only for this picture.

<img src="docs/layout.png" alt="The same resume before and after tailoring, with an identical design" width="100%">

## It catches the AI lying

Language models like to improve your resume by inventing things. Every rewritten line is compared with your original, and doubtful ones start switched off.

<img src="docs/honesty.gif" alt="Typing a false number, a new tool and an inflated verb, and each one being flagged" width="100%">

- The AI can only edit existing lines, and it can't add new ones. New projects come only from links you choose.
- `tailor/checks.py` looks for new numbers, tools, names, results nobody stated (such as "low latency"), words borrowed from the job post and inflated words such as "led". Lines it doubts start switched off.
- Lines it doubts go back to the AI once, to be rewritten using only your resume. An edit that drops a number or a tool you listed is repaired or thrown away.
- Research links are kept only if the app really opened or found that page.

These checks don't catch everything. Read the final file before you send it.

## You know where you stand

Skill names are matched by ordinary code. Requirements written as long sentences are read by your AI, and an answer in your favour counts only if it quotes words that are really in your resume. In the score, required skills count for 70%, nice-to-have skills for 15% and overall wording for 15%. If the opening only accepts certain degrees or years, you find out before you spend time on it.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/match-dark.png">
  <img src="docs/match-light.png" alt="Match score with the skills found and missing" width="100%">
</picture>

## It finds the project they will ask about

The app reads the company's public pages, connects what they build to work you have already done, and suggests what to say in the interview. Sources are linked, and anything without a confirmed one is marked.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/research-dark.png">
  <img src="docs/research-light.png" alt="A project linked to one of the company's products, with a talking point" width="100%">
</picture>

## You leave ready to apply

- **Can hiring software read it?** The app opens the finished file the way that software does. It checks your contact details, that lines come out whole and in order, your skills, your headings, odd symbols and the number of pages.
- **A cover letter that's true.** It's written from your resume, the posting and the research, in the posting's language. Each sentence is compared with your resume, and anything it doesn't back up is listed for you to fix. Edit it on the page, then copy it or download a Word file.

## How it works

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/flow-dark.png">
  <img src="docs/flow-light.png" alt="Your resume and the opening go into the match score, then company research, then AI edits pass an honesty check. You approve what goes into your PDF, and doubtful lines stay switched off." width="100%">
</picture>

**Built with** Python, FastAPI, scikit-learn, PyMuPDF, React, TypeScript, WebGL and Postgres. It works with keys from OpenRouter, Groq, OpenAI, Gemini or Claude.

| Part | What it does |
| --- | --- |
| `tailor/matching.py` | Match score: required skills 70%, nice-to-have 15%, TF-IDF text similarity 15% |
| `tailor/skills.txt` | What the app knows about skills: other names, what shows what, and tools of the same kind |
| `training/` | Labelled examples, the scorer, and the training script for the small model |
| `tailor/sources.py` | Reads the company's website, GitHub and news stories, plus Tavily search if you add a key |
| `tailor/ai.py`, `tailor/providers.py` | Prompts, checked answers, retries and rate limits for every provider |
| `tailor/layout.py`, `tailor/pdf_layout.py` | Put the changes into your own Word or PDF file |
| `tailor/projects.py` | Finds and reads your projects on GitHub or a website |
| `tailor/checks.py`, `tailor/readable.py` | Look for untrue claims, and check that software can read the finished file |
| `tailor/files.py` | Reads and writes Word files, and removes hidden data from photos |
| `tailor/accounts.py`, `tailor/account_api.py`, `tailor/database.py` | Accounts, passwords and saved work, in SQLite or Postgres |
| `tailor/settings.py` | What changes when the app is online |
| `server.py` | FastAPI server |
| `web/` | React site |

The match score is a guide. It isn't an employer's score.

## Run it

You need Python 3.12 or newer.

```
pip install -r requirements.txt
python server.py
```

Open http://localhost:8600 and choose **See a sample** to try it without a key.

## More

<details>
<summary><b>AI keys and models</b></summary>
<br>

Choose **Add AI key** and paste a key. The guide on that screen shows how to get a free [Groq](https://console.groq.com/keys) key, and that one key does everything, photos included. Free keys have a daily limit. When it runs out, the app says when to try again.

One [OpenRouter](https://openrouter.ai/keys) key can use a different model for each job:

| Job | Starting choice |
| --- | --- |
| Reading job photos | `google/gemini-3.5-flash-lite` (must accept images) |
| Writing the resume | `openai/gpt-oss-120b` |
| Researching the company | Same as writing, unless you choose another |

OpenAI, Gemini, Groq, Claude, and services that follow OpenAI's format (such as Ollama) also work. Groq accepts up to 3 photos at a time.

You can also use two keys: for example Groq for writing and research, and OpenRouter for photos. Paste the first key, then tick **Use a second key for photos**.

**Use OpenRouter for everything** (shown there when the second key is for another provider) makes that key the main one and keeps the old one as a backup. The app then uses the backup by itself when the main key has hit its limit.

Models ending in `:free` cost nothing but are often slow or busy, and may keep or train on what you send. OpenRouter [allows 50 free requests a day](https://openrouter.ai/docs/api-reference/limits), or 1,000 once you have bought $10 of credit. One application takes about 5 to 7. On an account without credit the app starts with `prime-intellect/intellect-4:free`, which wrote the most natural letters of the free models tried here in about 40 seconds for a whole application.

The key is kept in your browser. Untick **Remember in this browser** on a shared computer, and it goes when you close the tab. The server passes it to the provider you chose and doesn't store it.

</details>

<details>
<summary><b>How accurate the judging is</b></summary>

`training/` holds 769 labelled skills and 120 labelled rewrites about made-up people, and a scorer. Each skill is **shown**, **close** (you have MySQL, they want PostgreSQL) or **missing**.

| Checked on | Before | Now |
| --- | --- | --- |
| Short skill names, 262 (8 made-up people kept for testing) | 47% right | 98% right |
| Full sentences from real job posts, 100 | 66% right | 69% right |
| The same sentences: skills the person has that were found | 27% | 67% |
| Rewrites that add something untrue, 32 kept for testing: caught | 47% | 100% |
| Honest rewrites, 16 kept for testing: doubted by mistake | 1 | 4 |

Read these with care. The author of the skills file also wrote the made-up people, so the 98% flatters it. The real posts are the fairer test: their words were labelled before the app saw them, and nothing was changed afterwards. Long sentences are still hard, so check the list yourself.

**Jobs outside tech.** `training/fields.txt` has 12 more made-up people: a nurse, accountant, teacher, mechanical engineer, salesperson, chef, paralegal, warehouse team leader, recruiter, designer, developer and support agent. Six were used for practice. This is the first score of the other six, before and after the work:

| Six people kept for testing | Before | After |
| --- | --- | --- |
| Skills, 58 | 62% right | 97% right |
| Rewrites, true and untrue, 36 | 89% right | 89% right |
| Cover letter sentences, true and untrue, 24 | 88% right | 88% right |

Their mistakes were looked at after that, so later scores on them are no longer a fair test. The same author wrote these people and the skills file too. As a check in the other direction, each of the 12 was compared with the other 11 jobs: of 1,287 requirements, 10 came back as anything but "missing". Their own job scored 66% to 81%.

Skill names are looked up in `tailor/skills.txt`, which also lists ways people describe work without naming it ("Meet parents each term" shows communicating with parents). For sentences, a small logistic regression decides from 15 signals, such as how many of the named skills are shown and how many words are unknown. It is trained on 247 requirements. With each person judged by a model that never saw them, it was right 90.7% of the time and plain rules 89.1%.

With an AI key, the long sentences, and short skills the app finds nothing for, go to your AI in one question per job, with your career details but not your name or contact details. The app checks each quote against your resume and throws away an answer whose quote isn't there. Its own answer above is used then, and whenever the AI can't be reached.

On the same 100 sentences, `gpt-oss-120b` got 74 right and the app alone 69. Asked again about 35 of them, it changed 4 answers, which made it 71. So the gain is small and could be chance. It found more of the skills people do have (13 of 15, against 10), but it is poor at "close" and usually calls those missing.

To add a skill, add a line to `tailor/skills.txt`. Then:

```
python -m training.train
python -m training.score test --show
python -m training.fields all --show
```

The real sentences belong to the companies that posted them, so only the numbers made from them are here (`training/posts.csv`).

</details>

<details>
<summary><b>What happens to your layout</b></summary>
<br>

The download is your own PDF or Word file with only the wording and order changed. Fonts, colours, headings, lines and links stay as they were. For a PDF you see the real page before you download it.

- A reworded line that doesn't fit its space keeps your original wording, and the app tells you.
- PDFs often contain only the letters they use. When a changed line needs others, the app picks the closest font it can find and tells you.
- A project you add copies the style of your other projects. If the page is nearly full, it shows fewer points, or the app says which projects to switch off to make room.
- Scanned PDFs can't be read or edited. Upload a Word file instead.

A plain Word version is also there if you want one.

</details>

<details>
<summary><b>Who can apply, and comparing jobs</b></summary>
<br>

Some openings only accept certain colleges, degrees or years. The **Match** step compares those conditions with your resume and warns you before you spend time tailoring. Your summary, education, achievements and jobs are sent to your AI for this, not your name or contact details.

The last step ranks every job you've checked, in any tab, with the resume in the current tab. It shows your best match, which jobs may not accept you, and the skills that are missing most often. Without an account, the jobs are remembered in your browser until you remove them or press **Erase everything**.

</details>

<details>
<summary><b>Adding projects from GitHub or a link</b></summary>
<br>

On the **Resume** step, enter a GitHub username, a project link or a portfolio page. Tick the projects you want, up to six at a time. The AI writes each entry from that project's own page, and you can edit it. Copies of other people's projects aren't listed. Only public projects are visible, and GitHub allows about 60 lookups an hour. Your browser does these lookups, so visitors to a hosted copy don't use up each other's.

The **Match** step can also compare all your public GitHub projects with the job. **What to add** shows which projects cover a missing skill, quotes the line that proves it, and lists what it couldn't find. The app only reads GitHub. It never changes anything there.

On the **Tailor** step you choose which projects the final resume shows.

</details>

<details>
<summary><b>Accounts and privacy</b></summary>
<br>

You can use the app without an account. If you choose **Sign in** and create one, it saves as you work:

- your resume and original file
- every job you check
- the research and tailored version for each job

Open a saved job from **Results** to carry on where you left off. Anything already in the browser is added when you sign in.

- On your computer, everything is in `data/accounts.db` in this project's folder. Online, it's in your Neon database. Passwords are scrambled (scrypt) and can't be read back. Resumes and jobs aren't encrypted, so anyone who can open that file or database can read them.
- AI keys are never saved in an account.
- The app can't send email, so it doesn't check that an address is real. To set a new password for someone, run `python server.py reset-password name@example.com`. First make sure the person asking really owns the account.
- Each account can hold 200 jobs and 25 MB of resume files.
- **Your data**, at the bottom of the site, says in plain words what is kept and who sees it.
- **Delete account** removes the account and everything in it.
- To keep the database somewhere else, set `RESUME_TAILOR_DATA` to a folder.

When you run it yourself, the server only answers your own computer. To put it online, see **Put it online for free**.

</details>

<details>
<summary><b>Put it online for free</b></summary>
<br>

The app runs on [Render](https://render.com) and keeps accounts in [Neon](https://neon.com). Both have free plans.

1. Put this project in a public GitHub repository. `.gitignore` already leaves out your accounts, keys and `.env`.
2. In Neon, create a project in **AWS Asia Pacific (Singapore)** and copy its connection string.
3. In Render, choose **New**, then **Blueprint**, and pick the repository. Render reads `render.yaml`.
4. Paste the connection string when Render asks for `DATABASE_URL`, then deploy.

Good to know:

- The connection string is a password. Paste it only into Render, never into a file or a chat.
- The free site sleeps after 15 minutes without visitors, and the next visit takes about a minute to load.
- Each visitor uses their own AI key. There's no shared one.
- On the public site, **Another service** is switched off, so nobody can point the server at private addresses.
- To reset a password, run `reset-password` on your computer with `DATABASE_URL` set to the Neon connection string.
- For your own domain, add it in Render and set `SITE_HOST` to it. Change the two addresses in `web/index.html` too, so shared links show the right picture.

</details>

<details>
<summary><b>Change the website and run the tests</b></summary>
<br>

```
cd web
npm install
npm run build
```

Refresh the page to see your changes. If npm fails on Windows because a path is too long, move the project to a shorter folder.

```
pip install -r requirements-dev.txt
python -m pytest
```

To run the account tests on Postgres, set `TEST_DATABASE_URL` to an empty throwaway database. The tests delete every account in it, so never use your real one.

</details>

## Licence

PDF editing uses PyMuPDF, which is free under the AGPL. The whole app is therefore shared under the AGPL too (see `LICENSE`). If you put it online for others, they must be able to get its source code. On Render, the **Source code** link at the bottom of the site points to your GitHub repository by itself, so keep that repository public. Elsewhere, set `SOURCE_URL`.
