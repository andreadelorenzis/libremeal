# Privacy

Short version: **LibreMeal collects nothing.** There is no account, no analytics and no telemetry, in the app or on
this website. Your diary lives in a file on your own machine.

## The app

- **Your data stays where you install it.** Meals, your foods, goals, weight and reports are stored in one SQLite
  file (`data/libremeal.db`) on your computer, server or phone. Nobody else has a copy, including the author.
- **What goes to your AI provider.** To analyze a meal, LibreMeal sends the provider *you* chose the text you wrote,
  the photo you took or the voice note you recorded, together with the food database results it found. For the weekly
  report it sends your weekly numbers (averages, score, frequent foods). Nothing else: no name, no account, no
  history beyond that. What the provider does with it is in its own terms (for example
  [Gemini API](https://ai.google.dev/gemini-api/terms), [Anthropic](https://www.anthropic.com/legal/privacy)).
  With a local model (Ollama, LM Studio) nothing leaves your network.
- **What it downloads.** The food database, once, from the project's GitHub releases. Searches run on your machine.
- **No telemetry.** The app never reports usage, errors or anything else to the author.

## This website

- It is a static site hosted on GitHub Pages. It sets no cookies and loads no analytics, fonts or scripts from other
  sites.
- It asks the GitHub API for the repository's star count. Your browser makes that request, so GitHub sees your IP
  address, as it does for any visit to GitHub Pages ([GitHub's privacy statement](https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement)).
- The live demo runs entirely in your browser with example data. What you type in it is not sent anywhere.

## Contact

Questions about privacy: [andreaoffgrid.content@gmail.com](mailto:andreaoffgrid.content@gmail.com).
