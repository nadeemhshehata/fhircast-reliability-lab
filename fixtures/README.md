# Report-switch examples

These fictional cases use one issuer and one shared topic, t1. The offline replay has its own constants. It does not load this folder. Use the files as inputs and independent expectations when you build the extended lab.

## Positive path

1. Load **catalog.json** as the source of truth for patient, report, study and accession relationships. The lab uses urn:example:lab:accession as its sole accession issuer. Report D tests two studies.
2. Read **open-a.notification.json** as the event a mock hub has already broadcast. The hub supplied the opaque version v-lime. To model the initial open request, omit context.versionId and let the hub generate a version.
3. Use **update-a.request.json** as a proposed change to A. Supply the actual version from your hub if different. On acceptance, store M1 at 7 mm, advance the version and hold the local display callback.
4. Use **switch.expected.json** to check the six checkpoints in order. Generate B’s valid open, its close and A’s explicit reopen from the catalog. The deliberate control should violate a4 while still matching a6. Require a real callback attempt at a4. The expected file describes the guarded view, not a list of wire messages.

## Isolated negative paths

Reset to the open A snapshot before each negative case. This prevents an unrelated stale version from masking the intended error.

- **update-a-wrong-study.request.json** references S2 for a measurement on A. Both studies belong to P1. Reject the entire change and retain the original content and version.
- **open-b-unknown.request.json** uses UNKNOWN consistently in the order and study identifiers. The catalog expects ACC-B. Preserve the last confirmed A view, flag the conflict and block edits until reconciliation in the extended lab.

The identifier values, timestamps and version labels are examples. The lab borrows [FHIRcast STU3](https://fhircast.hl7.org/STU3/) event shapes with FHIR R4 resources and the [IHE IRA](https://profiles.ihe.net/RAD/IRA/volume-1.html) interruption sequence. The assertions are local design choices. These files provide no conformance certification, clinical data, vendor results or latency measurements. Keep tests on loopback.
