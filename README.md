# Resume Tailor

Upload your resume and a photo (or the text) of a job opening. The app shows how well you match, researches what the company builds, picks out which of your projects would interest them, and gives you the tailored resume in your own layout, plus an interview brief.

## Run it

You need Python 3.12 or newer.

```
pip install -r requirements.txt
python server.py
```

Open http://localhost:8600 and choose **See a sample** to try it without a key.

## Your AI key

Choose **Add AI key** and paste a key. One [OpenRouter](https://openrouter.ai/keys) key can use a different model for each job:

| Job | Starting choice |
| --- | --- |
| Reading job photos | `google/gemini-3.5-flash-lite` (must accept images) |
| Writing the resume | `openai/gpt-oss-120b` |
| Researching the company | Same as writing, unless you choose another |

OpenAI, Gemini, Groq, Claude, and services that follow OpenAI's format (such as Ollama) also work. Groq accepts up to 3 photos at a time.

You can also use two keys: for example Groq for writing and research, and OpenRouter for photos. Paste the first key, then tick **Use a second key for photos**.

Models ending in `:free` cost nothing but are often busy, and may keep or train on what you send.

The key is kept in your browser tab, or on your computer if you tick **Remember in this browser**. The server passes it to the provider you chose and doesn't store it.

## Your layout stays the same

The download is your own PDF or Word file with only the wording and order changed. Fonts, colours, headings, lines and links stay as they were. For a PDF you see the real page before you download it.

- A reworded line that doesn't fit its space keeps your original wording, and the app tells you.
- PDFs often contain only the letters they use. When a changed line needs others, the app picks the closest font it can find and tells you.
- A project you add copies the style of your other projects. If the page is nearly full, it shows fewer points, or the app says which projects to switch off to make room.
- Scanned PDFs can't be read or edited. Upload a Word file instead.

A plain Word version is also there if you want one.

## Who can apply

Some openings only accept certain colleges, degrees or years. The **Match** step compares those conditions with your resume and warns you before you spend time tailoring. Only your education, achievements and job dates are sent for this, not your name or contact details.

## Accounts

You can use the app without an account. If you choose **Sign in** and create one, it saves as you work:

- your resume and original file
- every job you check
- the research and tailored version for each job

Open a saved job from **Results** to carry on where you left off. Anything already in the browser is added when you sign in.

- On your computer, everything is in `data/accounts.db` in this project's folder. Online, it's in your Neon database. Passwords are scrambled (scrypt) and can't be read back. Resumes and jobs aren't encrypted, so anyone who can open that file or database can read them.
- AI keys are never saved in an account.
- The app can't send email, so it doesn't check that an address is real. To set a new password for someone, run `python server.py reset-password name@example.com`. First make sure the person asking really owns the account.
- Each account can hold 200 jobs and 25 MB of resume files.
- **Delete account** removes the account and everything in it.
- To keep the database somewhere else, set `RESUME_TAILOR_DATA` to a folder.

When you run it yourself, the server only answers your own computer. To put it online, see below.

## Put it online for free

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
- For your own domain, add it in Render and set `SITE_HOST` to it.

## Results

The last step ranks every job you've checked, in any tab, with the resume in the current tab. It shows your best match, which jobs may not accept you, and the skills that are missing most often. Without an account, the jobs are remembered in your browser until you remove them or press **Erase everything**.

## Add projects from GitHub or a link

On the **Resume** step, enter a GitHub username, a project link or a portfolio page. Tick the projects you want, up to six at a time. The AI writes each entry from that project's own page, and you can edit it. Copies of other people's projects aren't listed. Only public projects are visible, and GitHub allows about 60 lookups an hour. Online, all visitors share those, so you can set `GITHUB_TOKEN` to a token with no permissions to get far more.

The **Match** step can also compare all your public GitHub projects with the job. **What to add** shows which projects cover a missing skill, quotes the line that proves it, and lists what it couldn't find. The app only reads GitHub. It never changes anything there.

On the **Tailor** step you choose which projects the final resume shows.

## How it avoids false claims

- The AI can only edit existing lines, and it can't add new ones. New projects come only from links you choose.
- `tailor/checks.py` looks for new numbers, tools, names, words borrowed from the job post and inflated words such as "led". Lines it doubts start switched off.
- Research links are kept only if the app really opened or found that page.

These checks don't catch everything. Read the final file before you send it.

## How it works

| Part | What it does |
| --- | --- |
| `tailor/matching.py` | Match score: required skills 70%, nice-to-have 15%, TF-IDF text similarity 15% |
| `tailor/sources.py` | Reads the company's website, GitHub and news stories, plus Tavily search if you add a key |
| `tailor/ai.py`, `tailor/providers.py` | Prompts, checked answers, retries and rate limits for every provider |
| `tailor/layout.py`, `tailor/pdf_layout.py` | Put the changes into your own Word or PDF file |
| `tailor/projects.py` | Finds and reads your projects on GitHub or a website |
| `tailor/files.py` | Reads and writes Word files, and removes hidden data from photos |
| `tailor/accounts.py`, `tailor/account_api.py`, `tailor/database.py` | Accounts, passwords and saved work, in SQLite or Postgres |
| `tailor/settings.py` | What changes when the app is online |
| `server.py` | FastAPI server |
| `web/` | React site |

The match score is a guide. It isn't an employer's score.

## Change the website

```
cd web
npm install
npm run build
```

Refresh the page to see your changes. If npm fails on Windows because a path is too long, move the project to a shorter folder.

## Tests

```
pip install -r requirements-dev.txt
python -m pytest
```

To run the account tests on Postgres, set `TEST_DATABASE_URL` to an empty throwaway database. The tests delete every account in it, so never use your real one.

## Licence note

PDF editing uses PyMuPDF, which is free under the AGPL. The whole app is therefore shared under the AGPL too (see `LICENSE`). If you put it online for others, they must be able to get its source code. On Render, the **Source code** link at the bottom of the site points to your GitHub repository by itself, so keep that repository public. Elsewhere, set `SOURCE_URL`.
