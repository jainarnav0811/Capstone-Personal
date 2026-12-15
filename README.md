# Capstone-Personal 
See the [NSE data guide](docs/NSE_DATA.md) for how stock prices are synced.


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
