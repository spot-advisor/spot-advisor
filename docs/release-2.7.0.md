# Spot Advisor 2.7.0 source version

The v3 adviser can propose a route beyond the executor's shortlist. It works backward from the user's observable goal, identifies a failed assumption and recommends an action with an expected observation. When a checkpoint shows progress, the executor can continue locally. The [field guide](../skills/advisor/references/problem-solving.md) gives ten sourced questions for choosing a method.

In the paired development pilot, both prompts recovered the original simulated guest after a required consultation. The new version used 15 tool calls and the previous version used 9. Both healthy exporters completed seven ordered rows with four calls and zero consultations. The tie closed the pilot before the cross-domain test. Whether the new prompt improves recovery or prompts an agent to seek help on its own remains open. [Pilot manifest and replay](../eval/results/problem-solving-pilot/manifest.json)

## Install from this checkout

From a Git checkout of this version, run the following in PowerShell with Python 3.10 or newer. The installer backs up the previous copy and prints its path. For Claude Code, use its configured skill directory as the destination. [Host paths](install.md#1-install-the-skill)

```powershell
$skill = Join-Path $env:USERPROFILE '.agents/skills/advisor'
python scripts/install_skill.py $skill
python (Join-Path $skill 'scripts/ask_expert.py') --doctor
```

Check that the report names the installed script, gives version `2.7.0`, and shows `v3` as the skill's default protocol. A fresh agent session discovers the updated skill. To restore the previous copy, run `python scripts/install_skill.py $skill --restore-from <backup-path>` using the path printed by the installer.

The tagged installer and published release assets are available for [v2.6.1](https://github.com/spot-advisor/spot-advisor/releases/tag/v2.6.1).
