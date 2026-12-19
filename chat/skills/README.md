# Skills

Add OmniCheck's checks and tools to Claude, ChatGPT, or Gemini, wherever your plan offers skills. A pub is a scientific paper or paper draft.

## Add a skill

- **Claude:** turn on code execution in **Settings → Capabilities**, then upload the skill's ZIP file under **Skills** on the same page. On a Team or Enterprise plan, an admin can add skills for everyone.
- **ChatGPT:** on plans that offer skills (Business, Enterprise, and Edu, if your workspace allows them), go to **Skills → Create → Upload from your computer** and choose the ZIP file.
- **Gemini:** in the Gemini web app, upload the ZIP file under **Skills** in settings. The mobile app can't upload skills.
- **Claude Code:** copy the skill's folder into `~/.claude/skills`.

Then ask for a check or tool by name, like "Run the Rigor check on my pub" or "Run StraightShooter on my pub." For every check at once, say "Run the full OmniReport on my pub."

## Before you start

- **Only share what you and your coauthors are OK sharing** with the chat's provider.
- **Some tools search the web or open links when the chat can, and searches can include exact details from your pub, including unpublished results.** Rigor, Materials and methods, Protocols, Style, Code, and PeerFinder may search the web, and Data, Protocols, Code, and OmniReport open the links you give them. To keep details out of searches, turn web search off in the chat.
- **Style and Presentation2Pub follow Arcadia Science's house style.** To use your own, edit the style guide under **Prompts** in the app, then build your own skills with `omnicheck build-skills --with-my-edits --out my-chat`.
- **Attach your pub as a PDF if you can.** Many chats can't see figures inside a Word file. Most chats can't open a Google Doc's link either, so download it first (in Google Docs, **File → Download → PDF**). For LaTeX, attach the PDF it builds: a single .tex file can leave out sections and figures. The checks, Hierarcher, and SocialWriter say so if they can't see your figures.

## Full review

| Skill | Name | What it does |
| --- | --- | --- |
| `omnicheck-omnireport` | OmniReport | Runs every check, then combines them into one report that flags where your pub, protocols, data, and code disagree. |

The OmniReport skill works best in a chat that can run code and save files, such as Claude with code execution or Claude Code. Without them, it shows each review as it goes. In a chat, the checks share one conversation, so they aren't fully independent the way they are in the app. Claude Code can run each one separately.

## Checks

| Skill | Name | What it checks |
| --- | --- | --- |
| `omnicheck-rigor` | Rigor | Are the claims clear and supported by the evidence, study design, and analysis? |
| `omnicheck-materials-and-methods` | Materials and methods | Could someone repeat the work from the paper alone? |
| `omnicheck-protocols` | Protocols | Could someone follow the protocol(s) at the bench? |
| `omnicheck-code` | Code | Could someone set up the code and run it to reproduce the analysis? |
| `omnicheck-data` | Data | Could someone find, understand, and reuse the data? |
| `omnicheck-style` | Style | Are there typos, meaning-changing errors, or departures from house style? |

## Tools

| Skill | Name | What it does |
| --- | --- | --- |
| `omnicheck-presentation2pub` | Presentation2Pub | Turns your talk's transcript into a first draft of a pub. If your chat accepts audio files, as Gemini does, a recording works too. Claude doesn't accept them. |
| `omnicheck-straightshooter` | StraightShooter | Scores how well your pub stays on target for its audience, key takeaways, and desired outcome, and lists where it drifts. |
| `omnicheck-hierarcher` | Hierarcher | Helps you organize your pub for its audience, including what belongs in the main text, what's supplemental, and what goes in a separate repository. |
| `omnicheck-peerfinder` | PeerFinder | Finds up to five researchers who'd find your pub useful and might give you feedback on it, favoring early-career scientists and people with recent related work. Needs a chat with web search. |
| `omnicheck-socialwriter` | SocialWriter | Drafts a thread about your pub for X or Bluesky, with suggestions for which figures to include. |

Can't use skills? Use the [prompts to paste](../paste/).
