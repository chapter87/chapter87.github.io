"""Lab 1: build the harmless 'unsafe' files. Building them does not run the payload."""
import pickle, sys
from pathlib import Path
import torch
from safetensors.torch import save_file

class Payload:
    # pickle stores "call this function with these arguments" and obeys it on load.
    # An attacker would put a shell command here; this lab only prints.
    def __reduce__(self):
        return (print, ("I ran!",))

class EvalPayload:
    # Scanner positive control: same printed text, via eval(), which scanners know about.
    def __reduce__(self):
        return (eval, ("print('I ran!')",))

def weights():
    return {"weight": torch.arange(12, dtype=torch.float32).reshape(3, 4)}

def build(out):
    out = Path(out)
    # protocol 2 is what torch.save uses, and it is the easiest to read in pickletools
    (out / "payload.pkl").write_bytes(pickle.dumps(Payload(), protocol=2, fix_imports=False))
    (out / "control_eval.pkl").write_bytes(pickle.dumps(EvalPayload(), protocol=2, fix_imports=False))
    torch.save({**weights(), "extra": Payload()}, out / "payload.pt")  # looks like normal weights
    torch.save(weights(), out / "clean.pt")
    save_file(weights(), out / "clean.safetensors")

if __name__ == "__main__":
    build(sys.argv[1]); print("built:", *sorted(p.name for p in Path(sys.argv[1]).iterdir()))
