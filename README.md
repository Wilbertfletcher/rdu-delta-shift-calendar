# RDU Delta Shift Calendar

A Streamlit app for scheduling firefighters to work Delta flight days at RDU around
their fire-department shifts.

- **Workers** enter their name, fire department, shift (A, B or C), the weekdays they
  prefer to work, and which upcoming flight days they want or can't work. Only flight
  days when they are *off* fire duty are offered. Workers who aren't on a fire shift
  (e.g. weekend-only) choose **Not on a fire shift** and pick the weekdays they work.
- **The administrator** enters which days flights come in and need workers (and how
  many), and which days have no flights. They also set up each fire department's rotation.
- **Trades and changes:** in **Admin → ✏️ Edit roster** the admin can remove or add
  people on any flight day, or record a trade (two people swap days, or one covers the
  other). Changed days are marked ✎ and nothing else on the roster moves.
- **The calendar** shows each month with flight days, a suggested roster (people who are
  off fire duty, those who asked for the day first, then spread evenly) and any shortfall.
  The roster can be downloaded as CSV.

## Fire-department rotations

There are always three platoons: A, B and C. Each department picks one rotation:

| Schedule      | Pattern                                             | Cycle  |
|---------------|-----------------------------------------------------|--------|
| 24/48         | 24 on, 48 off — `ABC`                               | 3 days |
| 48/96         | 48 on, 96 off — `AABBCC`                            | 6 days |
| 24/24 (5/6)   | 5 shifts of 24 on/24 off, then 6 days off — `ABABACACACBCBCB` | 15 days |
| 24/24 Kelly (9-day) | 24 on/24 off/24 on/24 off/24 on, then 4 days off — `ABABCBCAC` | 9 days |
| Custom        | any string of A/B/C, one letter per day            | any    |

Each department also has an **anchor date**: a day on which A shift starts the cycle.
The admin page shows a 14-day preview so you can check it against the real department
calendar. If a department's rotation differs from these, choose *Custom* and type the
pattern.

An optional setting treats the day after a fire shift as unavailable too (a 24-hour
shift ends the next morning).

## Run locally

```bash
pip install -r requirements.txt
cp .streamlit/secrets.toml.example .streamlit/secrets.toml   # then set ADMIN_PASSWORD
streamlit run streamlit_app.py
```

Tests: `pip install pytest && python -m pytest`

## Deploy on Streamlit Community Cloud

1. Push this repo to GitHub.
2. Go to <https://share.streamlit.io>, click **Create app**, pick this repo, branch
   `main`, main file `streamlit_app.py`.
3. Under **Advanced settings → Secrets**, add:
   ```toml
   ADMIN_PASSWORD = "something-strong"
   ```
4. Deploy.

### Keep data permanently

Streamlit Community Cloud wipes the app's disk whenever the app restarts. To keep
everything, the app saves its data to a file in a **separate private GitHub repo** after
every change, and loads it back when it starts. Each change is a commit, so the repo's
history is also a full undo log.

1. **Make a private repo for the data.** On GitHub: **New repository**, name it
   `rdu-delta-data`, choose **Private**, tick **Add a README file**, **Create repository**.
2. **Make a token that can only touch that repo.** GitHub → your picture → **Settings** →
   **Developer settings** → **Personal access tokens** → **Fine-grained tokens** →
   **Generate new token**:
   - Name: `rdu-delta-app`; Expiration: up to a year (put a reminder in your calendar).
   - Repository access: **Only select repositories** → `rdu-delta-data`.
   - Permissions → Repository permissions → **Contents: Read and write**.
   - **Generate token** and copy it (it starts with `github_pat_`; you only see it once).
3. **Give it to the app.** On share.streamlit.io: your app's **⋮** → **Settings** →
   **Secrets**, and add under the admin password:
   ```toml
   DATA_REPO = "your-github-name/rdu-delta-data"
   DATA_TOKEN = "github_pat_..."
   ```
   **Save**. The app restarts.
4. **Check it.** Admin → Settings & backup should say *Saving every change to the private
   GitHub repo …*, and `data.json` appears in the data repo.

The first start saves the starting data (`seed/seed.json`) to the data repo; after that the
data repo is what the app loads. If the token expires or is wrong, the app keeps working
but shows a red **not being saved** warning to admins and does not overwrite the saved
copy. Make a new token and update `DATA_TOKEN`.

Never put the token in this (public) repo.

## Project layout

```
streamlit_app.py        # UI: Calendar, Worker sign-up, Admin
rdu_delta/rotation.py   # A/B/C rotation patterns and duty-day math
rdu_delta/planner.py    # availability + suggested roster
rdu_delta/storage.py    # SQLite storage, backup/restore
tests/                  # pytest
```
