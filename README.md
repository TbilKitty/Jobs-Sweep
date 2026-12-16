# Job Sweep

Emails David Rodgers a list of new marketing and communications jobs paying $95K+ in DC, Baltimore and Northern Virginia,
every **Tuesday and Thursday at about 8:45am Eastern**. The email looks the same every time, every title links to the
employer's own posting, and no job is ever sent twice.

## How it works

1. **Federal jobs:** taken from the official USAJOBS data feed (public-facing GS-13 to GS-15 jobs in the 1035, 1001, 0301, 1101 and 0343 series).
2. **State, county, university and nonprofit jobs:** found by AI web search (OpenAI or Claude), government first.
3. **Fixed rules, applied in code:** salary ≥ $95K, open now, no aggregator or general careers-page links, recent postings only.
4. **Fit check:** the AI keeps the good matches and writes a one-line *Fit* or *Stretch* note for each.
5. **Link check:** each link is opened; dead or expired postings are dropped.
6. **Repeat check:** jobs in `data/sent_jobs.json` are skipped, and new ones are added after sending.
7. **Email:** sent from your Gmail.

## Audriana's Opportunities tab

After David's email goes out, a separate search covers Audriana's four co-equal tracks — Government Contracts, Tax,
Policy Development and Legislative — each for jobs and student opportunities (Summer 2027, externships, clerkships,
fellowships, 3E/4E and December 2027-graduate programs). Every result gets an Apply / Track / Skip verdict and the full
analysis (duties, required vs. preferred, eligibility, résumé match, risks, credentials, career value, and the student
details). Results go on the **Audriana's Opportunities** tab (`…/#opportunities`) and in an email to Audriana only.
Settings are under `my_sweep:` in `config.yaml`. It keeps its own log (`data/my_sent.json`, `data/my_archive.json`)
and is never combined, deduplicated, ranked or compared with David's results. Turn it off with `enabled: false`,
or stop the email with `email: false`.

## Mission & Cover-Letter Lens

Every open job card in both tabs gets a collapsible **Mission & Cover-Letter Lens**: official mission, operating ethos,
the office's role, and, written separately for each person, candidate alignment, a cover-letter thesis, three points,
an employer-specific detail, the honest concern, what to avoid, official sources and a confidence label.
Employer research is cached in `data/lens_research.json` and shared, so an employer reads the same in both tabs. The
cover-letter advice is generated per person and never reused. It runs after both emails go out, up to `max_per_run`
cards per person (settings under `lens:` in `config.yaml`), so older open cards are filled over the next few runs.

## Views, filters and pay rules

Both tabs have the same sub-tabs — **Recommended**, **Highest Pay**, **Deadline Soonest**, **Newest** — which re-order the
same cards (no copies), so applied and dismissed marks are shared across views. Filters (track, jobs vs. student, work
arrangement, status, eligible now, deadline ≤ 14 days, location, paid only, minimum annual / hourly pay) work in every
view. Highest Pay ranks permanent jobs by realistic starting salary (published hiring range first, never the maximum)
separately from internships and temporary placements; hourly pay is annualized only for confirmed full-time year-round
jobs and labelled "est.". Passed deadlines move to a "Closed" section. Unpaid opportunities are excluded unless they are
law-firm placements with credible evidence of a paid hiring pathway (labelled "UNPAID LAW-FIRM PIPELINE").

## ✦ Wishing Well

A sub-tab inside Audriana's tab (`…/#wishing-well`): current government-contracts and tax ATTORNEY roles in Maryland,
DC, Chicago, Boston and Philadelphia, judged against her as of early 2028 (about 5.5 years of federal government contracting, JD
December 2027, February 2028 bar taken with results pending). Each role shows readiness, gaps to close, steps to take this year, a salary
ask with its argument and sources, and a remote/hybrid argument. Refreshes once a week after the regular sweep;
no email. Settings under `my_sweep: wishing_well:` in `config.yaml`.

## One-time setup (about 20 minutes)

1. **Create the repository.** On github.com, click **New repository**, name it `job-sweep`, choose **Private**, and click **Create**.
   Then click **uploading an existing file**, drag in everything from this folder (including the `.github` folder), and click **Commit changes**.
   *Tip: on a Mac, press Cmd+Shift+. in Finder to show the hidden `.github` folder.*
2. **Get the keys.**
   - **OpenAI key:** platform.openai.com → API keys → Create new secret key. Your account needs a payment method on file.
   - **USAJOBS key (free):** developer.usajobs.gov → Request API Key. It arrives by email.
   - **Gmail app password:** myaccount.google.com → Security → turn on 2-Step Verification → search "App passwords" → create one named "Job Sweep". Copy the 16 letters.
3. **Add the keys to GitHub.** In the repository, open **Settings → Secrets and variables → Actions → New repository secret**, and add each of these:

   | Name | Value |
   |---|---|
   | `OPENAI_API_KEY` | your OpenAI key |
   | `USAJOBS_API_KEY` | the key from the USAJOBS email |
   | `USAJOBS_EMAIL` | the email address you registered with USAJOBS |
   | `GMAIL_ADDRESS` | readuvall@gmail.com |
   | `GMAIL_APP_PASSWORD` | the 16-letter app password |

   *(Using Claude instead of OpenAI? Add `ANTHROPIC_API_KEY` and set `ai_provider: "anthropic"` in `config.yaml`.)*
4. **Test it.** Open **Actions → Job Sweep → Run workflow**.
   - Tick **Preview only** to build the email without sending it. The preview is under the run's **Artifacts**.
   - Leave it unticked to send a real email. In review mode, that email goes only to you.
5. **Go live.** In `config.yaml`, change `review_mode: true` to `review_mode: false` (click the pencil icon, edit, then **Commit changes**).
   From then on, David gets the emails and you're cc'd.

## Changing things later

Everything lives in `config.yaml`: who gets the emails, minimum salary, keywords, federal locations, David's profile, and which AI is used.
Edit it on github.com; the next run uses the new settings.

## If something breaks

- If a run fails, GitHub emails the account owner. Click into the run to see the log.
- If one source fails (for example, USAJOBS is down), the email still goes out with the rest.
- GitHub can start scheduled runs 5–30 minutes late. That's normal.

## Costs

- GitHub Actions: free for this.
- USAJOBS: free.
- OpenAI: one web-search call and one short review call per run. The cost varies by model; check the Usage page after the first few runs.
