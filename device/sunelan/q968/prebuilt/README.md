# Prebuilt kernel

`prebuilt/Image` is extracted from the approved kernel input `G:/AIWORK/SunelanQ968/boot.img`
(header v4, kernel_size 31,506,944 bytes) by the build workflow / packaging script.
It is not committed as a binary in this tree to keep the device tree reviewable;
the GitHub Actions workflow extracts it from the repository's `boot.img` before building.
If you build locally (not allowed in this project), place the extracted `Image` here.
