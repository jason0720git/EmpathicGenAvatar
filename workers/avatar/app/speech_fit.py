"""Fit a small portrait-specific correction from speech controls only at replay time."""
import argparse
import json
from pathlib import Path
import numpy as np

from .speech_metrics import PEOPLE, masks, signals

PROTOCOL = "genava-policy-v1"


def axes():
    # Only brow, lid and cheek residuals. Never fit mouth points.
    b = np.zeros((5,21,3))
    b[0,[1,2],1] = [.006,-.006]
    b[1,[1,2],0] = [-.007,.007]
    b[2,[1,2],1] = [.004,.004]
    b[3,[13,16],1] = [.005,.0016]
    b[4,[3,7],1] = -.005
    return b


def perturb(n):
    return np.random.default_rng(182).choice([-1.,1.],(n,len(axes())))*.7


def project(coefficients):
    return np.einsum("ik,kxy->ixy",coefficients,axes()).astype(np.float32)


def controls(data, rest):
    """Only SERA measurements available before Ditto rendering. Units are typical excursions."""
    rows = data["frames"]
    weights = np.array([row["weights"] for row in rows])
    names = data["names"]
    def bilateral(prefix):
        return (weights[:,names.index(prefix+"_L")]+weights[:,names.index(prefix+"_R")])*.5
    feature = np.column_stack([
        bilateral("Brow_Raise_Inner")/35, bilateral("Brow_Raise_Outer")/35,
        bilateral("Brow_Drop")/20, bilateral("Brow_Compress")/20,
        bilateral("Eye_Wide")/20, bilateral("Eye_Squint")/12, bilateral("Cheek_Raise")/22,
        *[np.array([row["head"][k] for row in rows])/6 for k in "xyz"]])
    return np.clip(feature-feature[rest].mean(0),-2,2)


def response(y):
    return np.column_stack([y["lift"]*.5, y["lid"]*1.4])


def ridge(x,y,penalty):
    return np.linalg.solve(x.T@x + np.eye(x.shape[1])*penalty,x.T@y)


def calibrate(data, reference, baseline, perturbed):
    rest, voiced, blink = masks(data, "fit")
    chosen = voiced & ~blink
    truth, before = signals(reference,rest),signals(baseline,rest)
    head = np.array([r["turn"]<=2 for r in data["frames"]])
    if not head[:len(perturbed)].all():
        raise ValueError("Probe data must be confined to training turns")
    # Estimate local derivatives on the identical speech signal with zero-mean
    # randomized probes. Omit the last second where audio contexts diverge.
    k = len(perturbed)
    probe = baseline.copy()
    probe[:k] = perturbed
    movement = response(signals(probe,rest))-response(before)
    eligible = (np.arange(k)<k-25)&~blink[:k]
    jac = ridge(perturb(k)[eligible],movement[:k][eligible],4.)
    correction = ridge(jac.T,np.eye(jac.shape[1]),1.6).T
    # Fit controls -> pose first. Gains are local to this camera setup.
    gains = []
    for key in ("pitch","yaw","roll"):
        seen, goal = before[key][chosen], truth[key][chosen]
        gain = (seen@goal+30)/(seen@seen+30)
        gains.append(np.clip(gain,-1.15,1.15))
    ratio = 1.
    if (voiced & blink).any():
        ratio = np.clip((truth["blink"][voiced&blink].mean()+10)/
                        (before["blink"][voiced&blink].mean()+10),.92,1.38)
    return correction, np.array(gains), ratio, jac


def fit(data, reference, baseline, perturbed, passes):
    rest, voiced, blink = masks(data, "fit")
    chosen = voiced & ~blink
    x = controls(data,rest)
    truth = signals(reference,rest)
    inverse, gains, ratio, _ = calibrate(data,reference,baseline,perturbed)
    coefficients = np.zeros((x.shape[1],len(axes())))
    for run, values in enumerate(passes):
        observed = signals(values,rest)
        residual = response(truth)[chosen]-response(observed)[chosen]
        update = ridge(x[chosen],residual,32) @ inverse
        coefficients += (.76 if run==0 else .52)*update
    # When refining a render, predict the desired change only from CC4 weights
    # and bone channels, then compensate for this portrait's own audio-driven
    # deviation. Never read the corresponding validation images from Unity.
    forecast = ridge(x[chosen],response(truth)[chosen],10)
    return coefficients,gains,ratio,inverse,forecast


def apply(data, params, prior=None):
    rest, _, blink = masks(data,"fit")
    x = controls(data,rest)
    coefficients, gains, ratio, inverse, forecast = params
    limits = np.array([1.,.95,.7,.72,.8])
    adjustments = x@coefficients
    if prior is not None:
        seen = response(signals(prior,rest))
        error = x@forecast-seen
        error[blink] = 0
        # Preserve wide-eye surprise, which is rare in the fitting set.
        error *= np.clip(1-np.abs(x[:,4:5]),0,1)
        feedback = np.clip(error@inverse,-.85,.85)
        feedback *= np.array([.58,.4,.38,.42,.28])
        feedback[rest] = 0
        # A short symmetric filter is affordable for offline replays.
        padded = np.pad(feedback,((1,1),(0,0)),mode="edge")
        adjustments += .2*padded[:-2]+.6*padded[1:-1]+.2*padded[2:]
    adjustments = np.clip(adjustments,-limits,limits)
    return dict(delta=project(adjustments),pose=np.tile(gains,(len(x),1)),closure=np.full(len(x),ratio))


def export_profile(path, params):
    """Store the reusable transform separately from the recording and its frame track."""
    coefficients, gains, ratio, inverse, forecast = params
    np.savez(path, protocol=PROTOCOL, coefficients=coefficients, gains=gains, ratio=ratio, inverse=inverse, forecast=forecast)


def reuse_profile(path, data, prior=None):
    with np.load(path, allow_pickle=False) as saved:
        if str(saved["protocol"]) != PROTOCOL:
            raise ValueError("Incompatible policy profile")
        params = tuple(saved[k] for k in ("coefficients","gains","ratio","inverse","forecast"))
    return apply(data,params,prior)


if __name__=="__main__":
    import hashlib
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("clip",type=Path)
    parser.add_argument("unity",type=Path)
    parser.add_argument("probe",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("trials",nargs="+",type=Path)
    args = parser.parse_args()
    args.output.mkdir(exist_ok=True,parents=True)
    data = json.loads(args.clip.read_text())
    if data.get("protocol") != PROTOCOL:
        raise ValueError("Use the nonverbal policy protocol")
    digest = hashlib.sha256(args.clip.read_bytes()).hexdigest()
    ref = np.load(args.unity/"motion.npy")
    for who in PEOPLE:
        for folder in [args.probe, *args.trials]:
            receipt = json.loads((folder/who/"receipt.json").read_text())
            expected = "probe" if folder == args.probe else "on" if folder == args.trials[0] else "fit"
            if (receipt["protocol"] != PROTOCOL or receipt["clip_sha256"] != digest
                    or receipt["variant"] != expected):
                raise ValueError("Mismatched replay, person or variant")
        samples = [np.load(p/who/"motion.npy") for p in args.trials]
        probe = np.load(args.probe/who/"motion.npy")
        params = fit(data,ref,samples[0],probe,samples)
        export_profile(args.output/f"{who}-profile.npz",params)
        track = apply(data,params,samples[-1] if len(samples)>1 else None)
        print(who, params[1].round(3),round(params[2],3),np.abs(track["delta"]).max())
        np.savez(args.output/f"{who}.npz",protocol=PROTOCOL,clip=digest,
                 coefficients=params[0],**track)
