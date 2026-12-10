# Spot Advisor v2.6.1

The executor owns research and implementation. If a check keeps failing, record the failed assumption and use a local probe or an upstream source to choose the next step. Advisor can suggest a more precise query, a focused refactor or a reason to stop. The counsel protocol returns a decision and a compact graph. Existing fixed and tiered callers remain supported.

The session reader accepts UTF-8 files with a byte order mark. If saved JSON is truncated, status and consultation return a redacted diagnosis before dispatch. Preserve the session and its journal, restore a verified copy if available and run status on the original path before retrying.

In the paired native Luna development check, both versions finished the interrupted export. Both also fixed the SQLite save but changed a protected test, so the frozen grader scored each version 1/2. Both business outputs passed independent checks. These runs establish no incremental benefit or change to the 60/100 product score. [Reproducible results](../eval/results/adaptive-defaults-luna-native/manifest.json)

## Install or upgrade

Install the tagged skill with the command below. The offline package contains the same five skill files. Check its SHA-256 against the checksum published alongside it before extracting the advisor directory. [Release downloads](https://github.com/spot-advisor/spot-advisor/releases/tag/v2.6.1)

```sh
npx skills add https://github.com/spot-advisor/spot-advisor/tree/v2.6.1 --skill advisor --global
```

Run the installed `scripts/ask_expert.py --doctor` with Python and check for version `2.6.1`. If the optional Codex integration is enabled, refresh its adapter from the same tag and preserve its existing settings. To roll back, restore the previous global skill directory and its matching hook backup. [Host paths and verification](install.md)
