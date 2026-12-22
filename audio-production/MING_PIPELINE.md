# Approved production pipeline — Ming narration

Approved by Eghosa on 22 December 2026. This is the default pipeline for synthetic long-form narration when a project calls for AI voices. It does not override his choice to record his own voice for ordinary chess, sports or documentary commentary.

## Engine and resource routing

- Ming 3.0 TTS 0.5B, Q8_0 GGUF (MIT), CPU audio.cpp v0.9.9. [Model](https://huggingface.co/audio-cpp/Ming-3.0-TTS-0.5B-GGUF) · [Runtime](https://github.com/0xShug0/audio.cpp).
- Daytona: 4 vCPU, 8 GiB, four workers with one inference thread each. Existing GitHub Actions secret DAYTONA_API_KEY is supplied only as an environment variable; never print or export it. Use free credits only, verify balance when available, use an ephemeral sandbox and delete on completion or failure. [Successful comparison](https://github.com/eghosa001/TOOLS/actions/runs/51095976420).
- Higgsfield: standard 8 GB sandbox, two concurrent workers with one thread each; four had only a small throughput improvement with greater memory pressure. Use the compatible portable runtime, isolated user-directory glibc wrapper when required, never replace system libc.
- Dot cloud CPU: eight inference threads total; four workers × two threads performed best on the tested host. Re-check actual resources and adapt each time. Workspaces can expire.
- Run all three simultaneously for approved production tasks when each is accessible and the available free balance allows it. Never start paid API/GPU compute, auto-renewal, or unrelated jobs. If one host fails, proceed on the others while diagnosing and avoid duplicating completed chunks.

## Measured throughput

| Host | Configuration | Recorded audio seconds per elapsed second |
|---|---|---:|
| Daytona | 4 × 1 thread | 0.8197 |
| Higgsfield | 2 × 1 thread | 0.4664 |
| Dot cloud | 4 × 2 threads | 1.0059 |

Combined estimated throughput is 2.292× real time, approximately 4m22s to synthesize 10 minutes of audio, excluding setup, transfers and editorial review. The three hosts have been benchmarked individually, not yet jointly as one production job. Do not present the combined estimate as measured.

## Production sequence and gates

1. Prepare a human-sounding script with clear sections, varied sentence cadence, natural transitions, correct names/pronunciations, and purposeful pacing. Avoid robotic over-explanation.
2. Create one approved voice reference and its exact transcript. Use identical model version, reference audio/embedding and voice settings on every host, with consistent sample rate. Do not independently redesign voices in each chunk.
3. Split at natural sentence/paragraph boundaries; use numbered chunks and a manifest for script version, hash, voice reference, worker, runtime, completion and retakes. Allocate work roughly in proportion to measured throughput, adjust from actual job results, and retain completed chunks.
4. Run short consistency test before full production; listen across host boundaries. Reject changing speaker identity, clipped or missing words, unnatural pauses, bad pronunciation and repeated audio. Retry only failing chunks. A verified decoder or throughput test is not a naturalness rating.
5. Assemble in sequence, smooth only joins as needed, verify full decode, no truncations, silence/clipping, missing lines or duplicate sections; match narration and actual visual beats. Normalize audio once at mastering. Deliver direct playable audio or video.
6. Export finished files to durable approved storage and remove only transient scratch data. Keep user-approved source masters, scripts, voice reference, and checks. No public publishing without separate explicit approval.

This document approves the engine and routing strategy; it does not independently authorize generation of unrelated videos or paid usage.
