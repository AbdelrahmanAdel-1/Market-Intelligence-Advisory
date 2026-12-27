# Team setup: run the dashboard with sign-in and real data

For teammates who pull `main` and want the full app running on their own laptop: the
dashboard, its API, its data, and sign-in (email and password, or Google).

Commands are for Windows PowerShell, run from the repository folder unless a step says otherwise.
It takes about 15 minutes.

## What git does not carry

Pulling `main` gives you all the code. These four things never go through git, on purpose:

| What | Why it's not in git | How you get it |
|---|---|---|
| `egx_gp_app_data.dump` (about 55 MB) | Data, not code: prices, news, model results | From the project owner, privately (step 3) |
| `dashboard_processed_data.zip` (about 3 MB) | Processed news for the dashboard; the news rights aren't confirmed for publishing | From the project owner, privately (step 5) |
| The Google keys (`GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`) | Secrets | From the project owner, privately (step 5) |
| Your auth secret (`BETTER_AUTH_SECRET`) | Secret, one per laptop | You generate it yourself (step 5) |

The database copy holds no accounts or passwords. Accounts live in each laptop's own database,
so everyone signs up on their own laptop. An account made on someone else's laptop doesn't exist on yours.

## 1. Pull and install

```powershell
git checkout main
git pull
.venv\Scripts\activate             # first time? see "Setup (once per laptop)" in README.md
pip install -r requirements.txt    # new: fastapi, scikit-learn, LightGBM for the API
cd dashboard
npm install                        # new: better-auth, pg
cd ..
```

## 2. Start the database

You need Docker Desktop running, and the root `.env` (copied from `.env.example`; see README.md).

```powershell
docker compose up -d
```

This starts PostgreSQL and applies every migration in `database/migrations/`, including
`V24` and `V25`, which create the sign-in tables.

## 3. Load the shared database copy

Put `egx_gp_app_data.dump` in the repository's `team-share\` folder (create it; git ignores it), then:

```powershell
docker cp team-share\egx_gp_app_data.dump egx-postgres:/tmp/
docker exec egx-postgres sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists --no-owner /tmp/egx_gp_app_data.dump'
docker exec egx-postgres rm /tmp/egx_gp_app_data.dump
```

`--clean` replaces the tables in your database with the shared copy. Anything you loaded
yourself before is replaced, and accounts you made earlier on this laptop are removed.

Check that it worked:

```powershell
docker exec egx-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "select model_label from model_runs order by 1"'
```

You should see `A_quant_only_risk_ranker`, `B_price_sentiment_risk_ranker` and `news_analysis_layer`.

No Docker? Restore with your own PostgreSQL 17 tools:
`pg_restore -d egx_gp --clean --if-exists --no-owner team-share\egx_gp_app_data.dump`.

## 4. Start the API (leave it running)

In a new terminal, from the repository folder:

```powershell
.venv\Scripts\activate
python -m uvicorn --factory egx_mi.api.risk_ranking:create_app --port 8000
```

Check it at http://localhost:8000/docs.

## 5. Set up and start the dashboard

1. Unzip `dashboard_processed_data.zip` into `dashboard\data\`, so you end up with
   `dashboard\data\processed\articles-index.json`. Alternatively, generate it yourself from the
   raw news file with `npm run prepare-data` (see `dashboard/README.md`).
2. Create your secrets file:
   ```powershell
   cd dashboard
   copy .env.example .env.local
   node -e "console.log(require('crypto').randomBytes(32).toString('base64'))"
   ```
3. Open `dashboard\.env.local` and fill it in:
   - `BETTER_AUTH_SECRET`: the value the last command printed. It's yours; don't share it.
   - `BETTER_AUTH_URL`: leave it as `http://localhost:3100`.
   - `DATABASE_URL`: the same value as `PG_DSN` in the root `.env`.
   - `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`: the values you got privately. Leave them empty
     if you only want email sign-in; the Google button then says it isn't set up.
4. Start it:
   ```powershell
   npm run dev
   ```
5. Open **http://localhost:3100**. Use 3100, not 3000: sign-in and Google are set up for this address.

For a demo or presentation, run the faster production version instead of `npm run dev`:
`npm run build`, then `npm start` (also on port 3100). `npm run dev` compiles each page the first
time you open it, so it feels slow; it's meant for changing code.
   You'll land on the sign-in page. Choose **Create an account**, or **Continue with Google**.

`.env.local` is git-ignored. Never commit it, never paste it in a chat, and never rename these
variables to start with `NEXT_PUBLIC_` (that would send them to the browser).

## For the project owner: let a teammate use Google sign-in

While the Google app is in testing mode, Google only lets listed accounts sign in. For each teammate:

1. Open Google Cloud Console, pick the project, then **APIs & Services → OAuth consent screen**
   (in newer consoles: **Google Auth Platform → Audience**).
2. Under **Test users**, click **Add users** and enter the teammate's Gmail address.
3. Send them the two Google values privately (not through git, not in a group chat).

The redirect URI `http://localhost:3100/api/auth/callback/google` already works for everyone,
because each person runs the app on their own laptop.

## When something goes wrong

| What you see | Cause and fix |
|---|---|
| Pages open but say they couldn't load data | The API isn't running (step 4), or the database copy isn't loaded (step 3) |
| News or Data & universe pages fail | `dashboard\data\processed\` is missing (step 5.1) |
| Google says `redirect_uri_mismatch` | You opened the app on another port. Use http://localhost:3100 |
| Google says "Access blocked" or that the app hasn't been verified | Your Gmail isn't a test user yet. Ask the project owner (see above) |
| "Google sign-in isn't set up on this server yet" | The Google values in `.env.local` are empty. Fill them in and restart `npm run dev` |
| The sign-in page errors right after you edit `.env.local` | Restart `npm run dev`: it reads `.env.local` only when it starts |
| `relation "user" does not exist` | The migrations didn't run. Run `docker compose run --rm flyway` |

## Rebuilding the data yourself (optional)

The database copy saves you from running the loaders and models. To rebuild from source
instead, you need the raw files under `data/` (also shared privately). Then follow "Load the data"
in README.md and the model scripts (`egx_mi.models.risk_daily`, `egx_mi.models.sentiment_daily`,
`egx_mi.models.news_analysis`). Each script's docstring explains how to run it.
