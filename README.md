# TICKEY News

Scheduled news for a small e-paper display. Every six hours the generator reads
RSS feeds, removes duplicate links and asks DeepSeek for concise summaries.
It targets 20 stories per topic across ten categories including AI for the US,
Taiwan, Hong Kong and China. Only complete pools are sent. A preview can come
from an approved publisher on the same story. No feeds, images, generated copy
or model responses are committed, cached between runs or uploaded as artifacts.

Install Pillow 12.2.0 on Python 3.12 and run `python -B -m unittest`.
Manual runs test only unless publication is explicitly selected. Publication
uses a configured HTTPS destination, a DeepSeek secret and GitHub OIDC.
It is restricted to the original repository and main branch.

The first scheduled or requested edition job each UTC month records its result
and run link under status/. This provides a public operations history and
regular repository activity. Only the reporting job can write repository
contents. It does not check out the project or receive publication credentials.
See [GitHub scheduled workflows](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/disable-and-enable-workflows)
for the 60-day inactivity policy.

RSS parsing and URL normalization adapt [Horizon v2.1.0](https://github.com/Thysrael/Horizon/tree/0bb2e09f1a568288aefa6bb995dc451e8a7e1528).
The upstream MIT notice is preserved in LICENSE.Horizon. Article and image
rights remain with their respective publishers.
