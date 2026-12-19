# Prompts to paste

Use an OmniCheck tool in any LLM chat, like Claude, ChatGPT, or Gemini. You don't need the app or an API key. A pub is a scientific paper or paper draft.

1. Open a file below and copy all of it.
2. Paste it into a new chat.
3. Attach or paste what the tool reads, in the same message or the next one:
   - **Most tools:** your pub.
   - **Protocols:** the protocols.io link, or a PDF exported from protocols.io if the protocol is private or a draft.
   - **Data:** the dataset's link (Zenodo, GEO, Dryad, figshare, or SRA), or the data files if they aren't deposited yet.
   - **Code:** a ZIP of the repository.
   - **Presentation2Pub:** your talk's transcript.

   If the prompt needs anything else, it asks.

## Before you start

- **Only share what you and your coauthors are OK sharing** with the chat's provider.
- **Some tools search the web or open links when the chat can, and searches can include exact details from your pub, including unpublished results.** Rigor, Materials and methods, Protocols, Style, Code, and PeerFinder may search the web, and Data, Protocols, Code, and OmniReport open the links you give them. To keep details out of searches, turn web search off in the chat.
- **Style and Presentation2Pub follow Arcadia Science's house style.** To use your own, replace the style guide in the prompt before you paste it: the text between `<StyleGuide>` and `</StyleGuide>` in Style and `<house_style>` and `</house_style>` in Presentation2Pub. Or use the app and edit the style guide under **Prompts**.
- **Attach your pub as a PDF if you can.** Many chats can't see figures inside a Word file. Most chats can't open a Google Doc's link either, so download it first (in Google Docs, **File → Download → PDF**). For LaTeX, attach the PDF it builds: a single .tex file can leave out sections and figures. The checks, Hierarcher, and SocialWriter say so if they can't see your figures.

## Checks

| File | Name | What it checks |
| --- | --- | --- |
| `rigor.txt` | Rigor | Are the claims clear and supported by the evidence, study design, and analysis? |
| `materials-and-methods.txt` | Materials and methods | Could someone repeat the work from the paper alone? |
| `protocols.txt` | Protocols | Could someone follow the protocol(s) at the bench? |
| `code.txt` | Code | Could someone set up the code and run it to reproduce the analysis? |
| `data.txt` | Data | Could someone find, understand, and reuse the data? |
| `style.txt` | Style | Are there typos, meaning-changing errors, or departures from house style? |
| `consolidate.txt` | Consolidate reviews | Run it last, in a new chat with the checks' reviews. It finds where your pub, protocols, data, and code disagree, and counts each check's issues. |

**Code** needs to read every script, so attach a ZIP of the repository (on GitHub, **Code → Download ZIP**) in a chat that can open ZIP files, such as one with code execution or file analysis turned on. A link usually isn't enough, because web search misses files. For code, the [skill](../skills/) or the app works better.

**For a full OmniReport in a chat,** run each check you want in its own new chat. Then open one more chat, paste `consolidate.txt`, attach your pub and the other materials you checked, and paste in the reviews. Separate chats keep the checks from influencing each other and keep each chat short enough for a free plan. The [skill](../skills/) and the app run every check for you.

## Tools

| File | Name | What it does |
| --- | --- | --- |
| `presentation2pub.txt` | Presentation2Pub | Turns your talk's transcript into a first draft of a pub. If your chat accepts audio files, as Gemini does, a recording works too. Claude doesn't accept them. |
| `straightshooter.txt` | StraightShooter | Scores how well your pub stays on target for its audience, key takeaways, and desired outcome, and lists where it drifts. |
| `hierarcher.txt` | Hierarcher | Helps you organize your pub for its audience, including what belongs in the main text, what's supplemental, and what goes in a separate repository. |
| `peerfinder.txt` | PeerFinder | Finds up to five researchers who'd find your pub useful and might give you feedback on it, favoring early-career scientists and people with recent related work. Needs a chat with web search. |
| `socialwriter.txt` | SocialWriter | Drafts a thread about your pub for X or Bluesky, with suggestions for which figures to include. |

Results vary with the chat app and model. For set models, cost limits, and saved results, use the [app](../../README.md).
