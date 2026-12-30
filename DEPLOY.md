# Publishing Diagno online (demo deployment)

**Read this first.** This guide publishes a *demo*: synthetic students only. Do **not** put real student names or marks on a public site.
If you want to use real data later, get written permission from the school and your supervisor first, and keep it off the public demo.

Tested here: production-mode safeguards (see section 4) and memory use. **Not tested here:** the Docker build itself and Render
(no Docker in my environment). If the first build fails, copy the red error lines from the Render log and ask for help.

## 1. What you will get

- A public HTTPS link such as `https://diagno-xxxx.onrender.com` that your supervisor can open from anywhere.
- Free-tier limits you must know (from Render's documentation, checked October 2026):
  - 512 MB RAM and a small share of CPU, so PDF reports and logins are slower than on your laptop.
  - The service **sleeps after 15 minutes without visitors**. The next visit takes up to about a minute to wake it.
  - The filesystem is **wiped on every restart or wake-up**. The database and generated PDFs are lost, and the demo data is created again.
    This is fine for a demo, but nothing users type in is kept. (A free Render database exists but expires after 30 days.)
  - Render may restart a free service at any time.
- Because of the sleep, **open the link 2 minutes before your supervisor does**.

## 2. Put the project on GitHub

1. Install Git from git-scm.com (default options). Create an account at github.com.
2. On github.com click **New repository**, name it `diagno`, choose **Private**, and do **not** tick "Add a README". Create it.
3. Open the `diagno` folder in VS Code, open **Terminal > New Terminal**, and run (change the text in capitals):
```
git config --global user.name "YOUR NAME"
git config --global user.email "YOUR-EMAIL-USED-ON-GITHUB"
git init
git add .
git commit -m "Diagno v1.1"
git branch -M main
git remote add origin https://github.com/YOUR-GITHUB-USERNAME/diagno.git
git push -u origin main
```
A browser window may ask you to sign in to GitHub the first time. Refresh the repository page: you should see your files.
`.gitignore` already keeps the database, trained models, PDFs and virtual environment out. Never commit passwords.

## 3. Create the web service on Render

1. Go to render.com and sign up (using "Sign in with GitHub" is easiest).
2. Click **New +** then **Web Service**, then **Build and deploy from a Git repository**. Allow Render to access your `diagno` repository.
3. Fill in: Name `diagno`; Region **Singapore** (closest to Malaysia); Branch `main`; Language **Docker**; Instance type **Free**.
4. Open **Advanced** and set **Health Check Path** to `/api/health`.
5. Add these **Environment Variables**:

| Name | Value |
|---|---|
| `DIAGNO_ENV` | `production` |
| `DIAGNO_SECRET` | a long random text (generate it below) |
| `DIAGNO_ADMIN_PASSWORD` | your own admin password, at least 8 characters |
| `DIAGNO_DEMO_DATA` | `true` (creates demo classes and students) |
| `DIAGNO_DEMO_PASSWORD` | password for the demo teacher `guru@diagno.my`, at least 8 characters |
| `DIAGNO_SCHOOL` | optional, the school name shown on PDF reports |

Generate the secret on your laptop (in the VS Code terminal with the virtual environment active):
```
python -c "import secrets; print(secrets.token_urlsafe(32))"
```
6. Click **Create Web Service**. The first build takes roughly 5 to 10 minutes (it installs the libraries and trains the AI).
   Watch the **Logs** tab. When it says the service is **Live**, click the link at the top.

Render's screens change from time to time, so button names may differ slightly.

## 4. What production mode does differently

- The app **refuses to start** unless `DIAGNO_SECRET` (24+ characters) and `DIAGNO_ADMIN_PASSWORD` (8+ characters) are set.
- The demo passwords `admin123` and `guru123` **do not exist** online; the passwords come from your environment variables.
- The login page hides the "Demo accounts" buttons.
- After 8 wrong passwords for an email, login is blocked for 10 minutes.
- Basic security headers are added to every response.
- With `DIAGNO_DEMO_DATA` empty or `false`, only the admin account is created. The admin then adds teachers and classes in the Admin and Classes pages.

Log in as the administrator with `admin@diagno.my` and the password you set. Teacher demo login: `guru@diagno.my` with `DIAGNO_DEMO_PASSWORD`.
Send these to your supervisor privately, not in a public place.

## 5. Updating the published site

Change your code, then:
```
git add .
git commit -m "Describe your change"
git push
```
Render rebuilds and redeploys automatically.

## 6. If something goes wrong

| Problem | What to do |
|---|---|
| Build fails | Open the Logs tab, copy the first red error and ask for help. |
| Service crashes with "out of memory" | In Render add `DIAGNO_DISABLE_SHAP` = `true`. This saves memory (about 70 MB in my test) and the explanations use a simpler method. |
| Page keeps loading for a minute | The free service was asleep. Wait and refresh. |
| "Production mode needs DIAGNO_SECRET..." in the logs | An environment variable is missing or too short. |
| Demo data disappeared | The free service restarted. This is expected on the free plan. |
| Cannot log in as admin | Use the password stored in `DIAGNO_ADMIN_PASSWORD`. If you change a variable, Render restarts the service and the accounts are created again with the new values. |

## 7. Other ways to show it without hosting

- Run it on your laptop (`run_server.bat`) and share your screen. It is the most reliable option on demo day.
- Record a screen video as a backup.
- For a data store that survives restarts you need a paid database or a paid always-on host. This is not required for a demo.
