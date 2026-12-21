# SmartInvest

SmartInvest is published at [the live site](https://jainarnav0811.github.io/SmartInvest-Capstone/).

## Where things live

| Folder or file | Purpose |
| --- | --- |
| `app/` | Website source and paper order ticket. Edit these for website changes. |
| `data/` | Saved stock lists, confirmed closing prices, and other data used to build the site. |
| `scripts/` | Python jobs that fetch data, build the site, and verify publication. |
| `tests/` | Checks for the NSE data sync. |
| `docs/NSE_DATA.md` | Details of the price sources, automatic schedule, and local sync commands. |
| `.github/workflows/` | GitHub Actions that publish the site and refresh stock and RBI news data. |

The generated `site/`, `SmartInvest.html`, and `.nse-cache/` are local outputs. They are ignored by Git and do not need to be committed.

## Everyday work

Work from the repository root in VS Code. To preview the site locally, follow the build commands in the [NSE data guide](docs/NSE_DATA.md). Changes to `app/`, `scripts/`, or `data/` should be reviewed in a pull request before merging into `main`.

The `headlines-data` branch holds automatically refreshed RBI headlines. Keep that branch: the news workflow writes to it. The live website is built and published from `main` by the **Update SmartInvest** workflow. The expanded NSE price cache is refreshed by **Sync expanded NSE data**.


## Google sign-in

1. Register a web app in the SmartInvest Firebase project.
2. In Firebase Authentication, enable Google as a sign-in provider and select the project's support email.
3. Under Authentication settings, add jainarnav0811.github.io to Authorized domains. Add your local preview hostname separately if needed.
4. Save the public Firebase web settings as JSON in the GitHub Actions repository variable SMARTINVEST_GOOGLE_AUTH. Use the same environment variable for local builds.
5. Run the **Update SmartInvest** workflow and test sign-in and sign-out on the published site.

<!-- The example below contains Firebase web settings, not OAuth secrets. -->

    {
      "apiKey": "<Firebase web API key>",
      "authDomain": "<project-id>.firebaseapp.com",
      "projectId": "<project-id>",
      "appId": "<Firebase web app ID>"
    }

Keep any OAuth client secrets in the provider console. Google sign-in gives each Firebase user a separate paper portfolio stored in that browser. Existing username and demo portfolios are separate.

[Firebase setup for Google](https://firebase.google.com/docs/auth/web/google-signin)
