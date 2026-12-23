# Generated protobuf code for cspot

`protobuf/*.pb.c` and `*.pb.h` are nanopb (0.4.9.3) output for the `.proto` and `.options` files in
`components/hatch_rest/cspot/cspot/protobuf/` (the cspot submodule). cspot's own build generates them
at build time with nanopb's Python generator; the firmware build has no such step, so the output is kept
here. Regenerate after moving the submodule to another cspot commit:

    cd components/hatch_rest/cspot/cspot
    python3 bell/external/nanopb/generator/nanopb_generator.py -I protobuf -D <this dir>/protobuf protobuf/*.proto
