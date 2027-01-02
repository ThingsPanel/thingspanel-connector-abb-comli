#!/usr/bin/env python3
"""Formal archive candidate check + catalog-entry generation for abb-comli / actility-thingpark only.

Stdlib only, read-only, no signing, no network, no installer writes.
Source/version/image/config digests are locked constants below; CLI parameters
must match them or the run is rejected. Archive sha256 in output is measured
from the input file given this run (e.g. a CI temporary export); the final
archive sha is whatever the maintainer locks and signs.
"""
import argparse, hashlib, io, json, re, sys, tarfile
from pathlib import Path

LOCKED = {
 "abb-comli": dict(version="1.0.0", repo="ThingsPanel/thingspanel-connector-abb-comli",
   commit="5ba77df31d257d2e3b963f9859712284158e69c0",
   index="sha256:9f5ff8c648d989d4fb02b46c5d8fc6f76feea7997814bad04f4dcddf2671beaa",
   template_sha256="eafcc3013e06fef824fd9f323f04511f2c84b69308dbfce2c107838c01a5075c",
   config={"amd64":"4d51c5587a9e2069350c6cbe06eb5ea203b0499d5ca32ec26e22eba3f652b72c",
           "arm64":"6fdfd97eb895eee1a08823a537efca7e29077e9179eb53cb55c38764ce2ef123"}),
 "actility-thingpark": dict(version="0.1.0", repo="ThingsPanel/thingspanel-connector-actility-thingpark",
   commit="d95666c074485a1887587ad37bdb91220e04e428",
   index="sha256:d7ad97a59b7b9f84e55f9ff377c683f4930a3d69bb42ddd8ced945c9861a4365",
   template_sha256="fbd022e581230ff65d26983c09f341fb2d82344adc2a873173df68c44605bc73",
   config={"amd64":"a55c42a338a1863670504e221766c9d45f64b7966874ab3ee9c8e60e840aa896",
           "arm64":"fde5623a467cce253bc36aa3a66c835048f49e104d17299a2ab16143c0d309bf"}),
}
DANGEROUS = ("Privileged","CapAdd","Devices","DeviceRequests","HostNetwork","HostPid","HostIpc","Volumes","OnBuild","Cmd","ExposedPorts")

def sha(b): return hashlib.sha256(b).hexdigest()
def fail(msg): raise ValueError(msg)

def check_archive(path, plugin, arch, locked):
    raw = Path(path).read_bytes()
    members = {}
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as tf:
        for m in tf:
            if m.isdir(): continue
            if not m.isfile() or m.name in members: fail("invalid/duplicate member "+m.name)
            if not re.fullmatch(r"(?:index\.json|manifest\.json|oci-layout|repositories|blobs/sha256/[a-f0-9]{64})", m.name):
                fail("unexpected member "+m.name)
            members[m.name] = tf.extractfile(m).read()
    def blob(desc):
        d = desc["digest"]
        if not re.fullmatch(r"sha256:[a-f0-9]{64}", d): fail("bad digest")
        body = members.get("blobs/sha256/"+d[7:])
        if body is None or len(body) != desc["size"] or sha(body) != d[7:]: fail("blob mismatch "+d)
        return body
    index = json.loads(members["index.json"])
    if len(index["manifests"]) != 1: fail("not single-platform archive")
    desc = index["manifests"][0]
    manifest = json.loads(blob(desc))
    config_body = blob(manifest["config"])
    if sha(config_body) != locked["config"][arch]: fail("config sha != locked fixed config")
    layers = ["blobs/sha256/"+l["digest"][7:] for l in manifest["layers"]]
    for l in manifest["layers"]: blob(l)
    if not layers: fail("no layers")
    docker, = json.loads(members["manifest.json"])
    if docker["Config"] != "blobs/sha256/"+locked["config"][arch] or docker["Layers"] != layers:
        fail("docker/OCI manifest differ")
    tag = "%s:%s-%s" % (plugin, locked["version"], arch)
    if docker.get("RepoTags") != [tag]: fail("RepoTags != fixed unique tag "+tag)
    # docker save legacy repositories metadata (installer managed_repositories
    #方式): exactly one repo/tag mapping to the last hash-verified layer.
    if "repositories" not in members: fail("repositories metadata missing")
    def unique_pairs(pairs):
        obj = {}
        for k, v in pairs:
            if k in obj: fail("duplicate repositories metadata key")
            obj[k] = v
        return obj
    repo, tg = tag.rsplit(":", 1)
    expected = {repo: {tg: layers[-1].rsplit("/", 1)[1]}}
    if json.loads(members["repositories"], object_pairs_hook=unique_pairs) != expected:
        fail("repositories metadata != exact fixed tag/last layer")
    # verify every blob's own digest name, including unreferenced variants
    for name, body in members.items():
        if name.startswith("blobs/sha256/") and sha(body) != name.rsplit("/", 1)[1]:
            fail("blob digest name mismatch "+name)
    cfg = json.loads(config_body)
    if cfg.get("architecture") != arch or cfg.get("os") != "linux": fail("wrong arch/os")
    rt = cfg.get("config") or {}
    if rt.get("User") != "65534:65534": fail("User != 65534:65534")
    if rt.get("Entrypoint") != ["/app"]: fail("Entrypoint != [/app]")
    labels = rt.get("Labels") or {}
    want = {"org.opencontainers.image.source": "https://github.com/"+locked["repo"],
            "org.opencontainers.image.revision": locked["commit"]}
    if labels != want: fail("OCI labels != locked source/revision only: %r" % labels)
    for k in DANGEROUS:
        if rt.get(k): fail("dangerous default config "+k)
    return dict(image_id="sha256:"+locked["config"][arch], manifest_id=desc["digest"],
                image_archive_size=len(raw), image_archive_sha256=sha(raw),
                archive_sha_note="measured from this input file (CI temporary export); final archive sha is maintainer-locked")

def check_template(path, plugin, locked):
    raw = Path(path).read_bytes()
    if sha(raw) != locked["template_sha256"]: fail("template_sha256 mismatch")
    e = json.loads(raw)
    if e.get("id") != plugin or e.get("version") != locked["version"]: fail("template id/version mismatch")
    if e.get("entrypoint") != "/app" or e.get("kind") != "service" or e.get("args"): fail("template identity mismatch")
    if e.get("health") != {"port":9001,"path":"/health"}: fail("template health != 9001/health")
    plat = e.get("platform") or {}
    if plat.get("http_port") != 9001 or plat.get("service_identifier") != plugin: fail("template platform mismatch")
    return e

def candidate_entry(template, meta, plugin, arch, locked, store):
    e = dict(template)
    e["env"] = list(template["env"]) + (["SERVICE_SYNC_INTERVAL=10s"] if "SERVICE_SYNC_INTERVAL=10s" not in template["env"] else [])
    e.update(image_id=meta["manifest_id"] if store=="containerd" else meta["image_id"],
             image_archive_size=meta["image_archive_size"], image_archive_sha256=meta["image_archive_sha256"],
             image_platform="linux/"+arch, source_commit=locked["commit"],
             delivery="on-demand")
    return e

def check_merge(catalog_path, new_entries):
    cat = json.loads(Path(catalog_path).read_text())
    plugins = cat["plugins"]
    if len(plugins) != 100: fail("baseline catalog must have exactly 100 entries, got %d" % len(plugins))
    before = json.dumps(plugins, sort_keys=True)
    ids = [p["id"] for p in plugins]
    if len(set(ids)) != 100: fail("baseline duplicate ids")
    for e in new_entries:
        if e["id"] in ids: fail("candidate id already in baseline: "+e["id"])
    merged = plugins + new_entries
    if json.dumps(merged[:100], sort_keys=True) != before: fail("original 100 entries changed")
    if len(merged) != 102 or len({p['id'] for p in merged}) != 102: fail("merged must be 102 unique")
    return dict(baseline=100, merged=102, original_unchanged=True)

def check_entry(e, arch, store):
    """Validate one real candidate entry file content against locked constants.
    Placeholder/zero/missing values are rejected, never accepted."""
    if not isinstance(e, dict): fail("entry is not an object")
    if set(e) >= {"candidate_entry"} and isinstance(e.get("candidate_entry"), dict):
        e = e["candidate_entry"]
    plugin = e.get("id")
    if plugin not in LOCKED: fail("entry id not a locked plugin: %r" % (plugin,))
    locked = LOCKED[plugin]
    def no_placeholder(v, where):
        if v is None: fail("placeholder null at "+where)
        if isinstance(v, str) and re.fullmatch(r"(sha256:)?0{40,64}", v): fail("placeholder zero digest at "+where)
        if isinstance(v, dict):
            for k, x in v.items(): no_placeholder(x, where+"."+k)
        if isinstance(v, list):
            for i, x in enumerate(v): no_placeholder(x, "%s[%d]" % (where, i))
    no_placeholder(e, plugin)
    if e.get("version") != locked["version"]: fail(plugin+" version not locked")
    if e.get("source_commit") != locked["commit"]: fail(plugin+" source_commit not locked release commit")
    if e.get("image_platform") != "linux/"+arch: fail(plugin+" image_platform != linux/"+arch)
    if store == "classic":
        if e.get("image_id") != "sha256:"+locked["config"][arch]:
            fail(plugin+" image_id != locked fixed config sha256")
    else:
        if not re.fullmatch(r"sha256:[a-f0-9]{64}", e.get("image_id") or ""):
            fail(plugin+" containerd image_id (manifest) malformed")
    if not re.fullmatch(r"[a-f0-9]{64}", e.get("image_archive_sha256") or ""):
        fail(plugin+" image_archive_sha256 malformed")
    if not isinstance(e.get("image_archive_size"), int) or e["image_archive_size"] <= 0:
        fail(plugin+" image_archive_size invalid")
    if e.get("entrypoint") != "/app" or e.get("kind") != "service" or e.get("args"):
        fail(plugin+" entry identity mismatch")
    if e.get("health") != {"port":9001,"path":"/health"}: fail(plugin+" health != 9001/health")
    plat = e.get("platform") or {}
    if plat.get("http_port") != 9001 or plat.get("service_identifier") != plugin:
        fail(plugin+" platform mismatch")
    if e.get("delivery") != "on-demand": fail(plugin+" delivery != on-demand")
    return e

def check_both(entry_paths, catalog_path, arch, store):
    entries = [check_entry(json.loads(Path(x).read_text()), arch, store) for x in entry_paths]
    if {e["id"] for e in entries} != set(LOCKED):
        fail("--both needs exactly the two locked plugins, got %r" % [e["id"] for e in entries])
    return check_merge(catalog_path, entries)

INCOMPAT = [
 "legacy build_connector_catalog.py requires entry version=='1.0.0': actility-thingpark 0.1.0 rejected (maintainer ruling needed)",
 "legacy image_metadata rejects any Labels: locked source/revision OCI labels conflict (validator change needed, not relaxed here)",
 "legacy builder expects source/connectors/<id>/ template tree + one shared source_commit: these are per-repo release commits",
 "catalog/agent map only platform.http_port=9001 (/health, service http_address {alias}:{http_port}); actility webhook 9002 has no catalog port field",
 "signing, new plugin-connectors tag, catalog version/published_at/agent_sha256, installer_commit: maintainer only (never sign locally)",
]
PROXY_LIMITS = [
 "9002 webhook inbound: catalog/agent expose only 9001; ThingPark callbacks need an extra ingress/reverse-proxy or agent port-mapping change - catalog alone cannot solve",
 "runtime token, backend URL, MQTT broker/voucher injection: installer/platform side, not catalog fields",
 "binding data (webhook_id/token/device_euis; ABB host/port/points) via backend service-access reconcile, not catalog",
]

def run(args):
    if args.both:
        if not args.catalog: fail("--both requires --catalog <actual catalog file>")
        out = dict(mode="both", arch=args.arch, store=args.store,
                   merge_check=check_both(args.both, args.catalog, args.arch, args.store),
                   incompatibilities=INCOMPAT, proxy_side_limits=PROXY_LIMITS)
        print(json.dumps(out, indent=2, sort_keys=True, ensure_ascii=False))
        return 0
    locked = LOCKED[args.plugin]
    if args.version != locked["version"]: fail("version not locked")
    if args.commit != locked["commit"]: fail("commit not locked")
    meta = check_archive(args.archive, args.plugin, args.arch, locked)
    template = check_template(args.template, args.plugin, locked)
    entry = candidate_entry(template, meta, args.plugin, args.arch, locked, args.store)
    out = dict(plugin=args.plugin, arch=args.arch, store=args.store, archive=meta,
               candidate_entry=entry, incompatibilities=INCOMPAT, proxy_side_limits=PROXY_LIMITS)
    if args.catalog:
        # single-entry mode verifies baseline integrity only; real 100->102
        # merge check is --both ENTRY1 ENTRY2 --catalog CATALOG
        cat = json.loads(Path(args.catalog).read_text())
        if len(cat["plugins"]) != 100: fail("baseline != 100")
        if entry["id"] in [p["id"] for p in cat["plugins"]]: fail("already in baseline")
        out["merge_check"] = dict(baseline=100, candidate_new=True,
            note="full 102 check runs with --both (both candidate entries)")
    print(json.dumps(out, indent=2, sort_keys=True, ensure_ascii=False))
    return 0

def synth(plugin, arch, locked, user="65534:65534", revision=None, repositories="ok"):
    cfg = {"architecture":arch,"os":"linux","config":{"User":user,"Entrypoint":["/app"],
      "Labels":{"org.opencontainers.image.source":"https://github.com/"+locked["repo"],
                "org.opencontainers.image.revision":revision or locked["commit"]}},
      "rootfs":{"type":"layers","diff_ids":[]}}
    cb = json.dumps(cfg, sort_keys=True).encode(); layer = b"layer-"+plugin.encode()
    man = {"schemaVersion":2,"mediaType":"application/vnd.oci.image.manifest.v1+json",
      "config":{"mediaType":"application/vnd.oci.image.config.v1+json","digest":"sha256:"+sha(cb),"size":len(cb)},
      "layers":[{"mediaType":"application/vnd.oci.image.layer.v1.tar","digest":"sha256:"+sha(layer),"size":len(layer)}]}
    mb = json.dumps(man, sort_keys=True).encode()
    index = {"schemaVersion":2,"manifests":[{"mediaType":man["mediaType"],"digest":"sha256:"+sha(mb),"size":len(mb)}]}
    tag = "%s:%s-%s" % (plugin, locked["version"], arch)
    docker = [{"Config":"blobs/sha256/"+sha(cb),"RepoTags":[tag],
               "Layers":["blobs/sha256/"+sha(layer)]}]
    repo, tg = tag.rsplit(":", 1)
    repos = {repo: {tg: sha(layer)}}
    if repositories == "extra":
        repos[repo]["extra-tag"] = sha(layer)
    elif repositories == "wrong-layer":
        repos = {repo: {tg: "0"*64}}
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tf:
        for name, body in [("index.json",json.dumps(index).encode()),("manifest.json",json.dumps(docker).encode()),
                           ("oci-layout",b'{"imageLayoutVersion":"1.0.0"}'),
                           ("blobs/sha256/"+sha(mb),mb),("blobs/sha256/"+sha(cb),cb),
                           ("blobs/sha256/"+sha(layer),layer),
                           ("repositories",json.dumps(repos).encode())]:
            info = tarfile.TarInfo(name); info.size = len(body); tf.addfile(info, io.BytesIO(body))
    return buf.getvalue(), sha(cb)

def self_test():
    import tempfile, os
    results = []
    with tempfile.TemporaryDirectory() as td:
        for plugin in LOCKED:
            locked = dict(LOCKED[plugin]); locked["config"] = dict(locked["config"])
            for arch in ("amd64","arm64"):
                raw, cfgsha = synth(plugin, arch, locked)
                locked["config"][arch] = cfgsha  # self-test only: synthetic config replaces fixed value
                p = os.path.join(td, plugin+"-"+arch+".tar"); Path(p).write_bytes(raw)
                meta = check_archive(p, plugin, arch, locked)
                results.append((plugin+"/"+arch+" normal", meta["image_id"]=="sha256:"+cfgsha))
            # negatives
            raw, cfgsha = synth(plugin, "amd64", locked, user="0:0")
            p = os.path.join(td,"neg.tar"); Path(p).write_bytes(raw)
            try: check_archive(p, plugin, "amd64", locked); results.append((plugin+" root rejected", False))
            except ValueError: results.append((plugin+" root/config rejected", True))
            raw, _ = synth(plugin, "amd64", locked, revision="0"*40)
            Path(p).write_bytes(raw)
            try: check_archive(p, plugin, "amd64", locked); results.append((plugin+" revision rejected", False))
            except ValueError: results.append((plugin+" revision/config rejected", True))
        # repositories metadata negatives
        for mode in ("extra", "wrong-layer"):
            locked = dict(LOCKED["abb-comli"]); locked["config"] = dict(locked["config"])
            raw, cfgsha = synth("abb-comli", "amd64", locked, repositories=mode)
            locked["config"]["amd64"] = cfgsha
            p = os.path.join(td, "repos-"+mode+".tar"); Path(p).write_bytes(raw)
            try: check_archive(p, "abb-comli", "amd64", locked); results.append(("repositories "+mode+" rejected", False))
            except ValueError: results.append(("repositories "+mode+" rejected", True))
        # --both real merge entry files
        def entry_file(plugin):
            lk = LOCKED[plugin]
            e = dict(id=plugin, version=lk["version"], source_commit=lk["commit"],
                     image_platform="linux/amd64", image_id="sha256:"+lk["config"]["amd64"],
                     image_archive_sha256=sha(b"archive-"+plugin.encode()), image_archive_size=12345,
                     entrypoint="/app", kind="service", args=[],
                     health={"port":9001,"path":"/health"},
                     platform={"http_port":9001,"service_identifier":plugin}, delivery="on-demand")
            ep = os.path.join(td, plugin+"-entry.json"); Path(ep).write_text(json.dumps(e)); return ep, e
        e1, _ = entry_file("abb-comli"); e2, e2obj = entry_file("actility-thingpark")
        cat = {"plugins":[{"id":"p%d"%i} for i in range(100)]}
        cp = os.path.join(td,"cat.json"); Path(cp).write_text(json.dumps(cat))
        ok = check_both([e1, e2], cp, "amd64", "classic")
        results.append(("--both merge 100->102 unchanged", ok["merged"]==102 and ok["original_unchanged"]))
        # placeholder entry rejected
        bad = dict(e2obj, image_archive_sha256="0"*64)
        bp = os.path.join(td,"bad-entry.json"); Path(bp).write_text(json.dumps(bad))
        try: check_both([e1, bp], cp, "amd64", "classic"); results.append(("placeholder entry rejected", False))
        except ValueError: results.append(("placeholder entry rejected", True))
        # baseline already containing a candidate (original changed) rejected
        cat2 = {"plugins":[{"id":"abb-comli"}]+[{"id":"p%d"%i} for i in range(99)]}
        Path(cp).write_text(json.dumps(cat2))
        try: check_both([e1, e2], cp, "amd64", "classic"); results.append(("baseline-changed rejected", False))
        except ValueError: results.append(("baseline-changed rejected", True))
        # merge checks
        cat = {"plugins":[{"id":"p%d"%i} for i in range(100)]}
        cp = os.path.join(td,"cat.json"); Path(cp).write_text(json.dumps(cat))
        ok = check_merge(cp, [{"id":"abb-comli"},{"id":"actility-thingpark"}])
        results.append(("merge 100->102 unchanged", ok["merged"]==102))
        cat["plugins"][0] = {"id":"abb-comli"}; Path(cp).write_text(json.dumps(cat))
        try: check_merge(cp, [{"id":"abb-comli"},{"id":"actility-thingpark"}]); results.append(("dup rejected", False))
        except ValueError: results.append(("duplicate/baseline-change rejected", True))
    for name, ok in results: print(("PASS " if ok else "FAIL ")+name)
    print("self-test note: synthetic config sha substituted for locked fixed values inside self-test only")
    return 0 if all(ok for _,ok in results) else 1

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--plugin", choices=sorted(LOCKED))
    ap.add_argument("--arch", choices=("amd64","arm64"))
    ap.add_argument("--version"); ap.add_argument("--commit")
    ap.add_argument("--archive"); ap.add_argument("--template"); ap.add_argument("--catalog")
    ap.add_argument("--both", nargs=2, metavar=("ENTRY1","ENTRY2"),
                    help="real merge check: two candidate entry JSON files + --catalog actual catalog")
    ap.add_argument("--store", choices=("classic","containerd"), default="classic")
    a = ap.parse_args()
    try:
        sys.exit(self_test() if a.self_test else run(a))
    except (ValueError, KeyError, json.JSONDecodeError) as e:
        print("REJECTED:", e); sys.exit(1)
