# Gary Neville Was Right About Trent

The film opens with Neville’s March 2025 warning and narration about Real Sociedad's starting lineup on 2 December 2026. That lineup is the cutoff for the selection story. The revised edit uses footage and photographic stills throughout, with captions during narration. The four inserts play without added captions. The edit has no added top labels, panels or title cards. The closing narration finishes over footage that fades out. Music attribution is in the description draft.

The narration uses the ElevenLabs Instant Voice Clone named **Ashley Ratau - Ash Football Narration**. The training audio was assembled from five sections of Ashley's narration from *Carles Puyol Was Right All Along* and cleaned with audio isolation. Multilingual v2 gave the closer delivery in an opening comparison with Eleven v4. The narration is 10% faster than in the first cloned-voice cut, at a pitch-preserving tempo of 0.946 relative to the raw voiceover. Consecutive narration scenes have about half a second of breathing room with the music continuing underneath. Shots and captions follow the updated narration timing.

The copyright revision replaces the excerpts from the Villarreal, Racing and Sevilla broadcasts with licensed archive photos, Real Madrid training footage, existing presentation footage and generic AI-generated football cutaways. It also removes two Villarreal broadcast ambience samples. The replacement shots retain the original cue points. Image credits and the cutaway disclosure are in the description.

## Rebuild

Run these commands from this folder after running `bash scripts/check-cloud.sh` at the repository root.

1. Put the source videos in `assets/clips/` as `<YouTube ID>.mp4`. The IDs appear in `script.json` and `visual_plan.json`. Use the repository's documented yt-dlp format.
2. Add the three tracks listed in the description to `assets/music/`, with each track's title as the filename plus `.mp3`.
3. Run `python3 fetch_stills.py`, `python3 prepare_broll.py` and `python3 fetch_claim_stills.py`. Extract the production archive of generated cutaways into `assets/broll/`.
4. Configure the ElevenLabs API key and set `ELEVENLABS_VOICE_ID` to the ID of **Ashley Ratau - Ash Football Narration** in the account. Run `python3 produce_audio.py` to generate the narration and its timestamp alignment.
5. Run `python3 build.py --plan` to check the shot ranges. Run `python3 build.py` for the master. It contains a captioned 1080p video track and stereo AAC.

## Reporting

- Neville names both Valverde and Dani Carvajal on *Stick to Football* on 27 March 2025. The original video reaches the warning at about 34:11. https://www.youtube.com/watch?v=Alfy5o0aBgY&t=2051s
- Valverde started at right-back against Real Sociedad while Trent and Dumfries started on the bench. https://www.realmadrid.com/en-US/news/football/first-team/latest-news/once-inicial-del-real-madrid-frente-a-la-real-sociedad-02-12-2026
- Mourinho praised Trent's tactical reading against Inter and described midfield as a makeshift role. https://www.realmadrid.com/en-US/news/football/first-team/press-conference/mourinho-08-09-2026
- Against Villarreal, Madrid replaced Trent with Vinícius in the 52nd minute. Vinícius was later sent off. Valverde assisted the winner and moved to right-back. https://www.realmadrid.com/en-US/news/football/first-team/reports/cronica-real-madrid-villarreal-j8-liga-10-10-2026
- Madrid withdrew Trent in the 57th minute against Celta. Trent had five league starts as of the 2 December reporting. The film uses starts and dated match examples because the reported aggregate minutes after Villarreal differ across sources. https://www.laliga.com/en-GB/match/temporada-2026-2027-laliga-ea-sports-real-madrid-rc-celta-13 · https://www.liverpool.com/liverpool-fc-news/features/trent-alexander-arnold-mourinho-madrid-34999365

Broadcast, interview and still-image usage rights remain unverified. Incompetech’s music license and attribution are included in the description draft.
