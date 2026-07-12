---
name: radio-operator
description: Safely operate Hermes Radio Operator's receive-only SDR++ and ADS-B tools.
---

# Radio Operator

Use the `radio_operator` toolset for receive-only radio work. Check
`radio_status` before changing state, never claim an action succeeded without
tool readback, and report missing or stale observations plainly. One tuner can
normally have only one active consumer. Never use these tools to transmit,
interfere, spoof, jam, or evade local rules. This is the minimal V1 placeholder;
the complete operating workflow is delivered in Plan 005.
