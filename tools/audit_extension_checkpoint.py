#!/usr/bin/env python3
"""Require source-bound execution evidence for every compiled extension profile."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'python/graphmine'))
from graphmine.evidence import capabilities,native_worker_inventory
from audit_native_runtime import build_evidence


def sha(path):
    with Path(path).open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--gpu-uuid',action='append',default=[],help='Require every compiled GPU profile to have evidence from this GPU UUID; repeat for multiple devices')
    args=parser.parse_args();build=args.build.resolve()
    os.environ['GRAPHMINE_NATIVE_LIBRARY']=str(build/'libgraphmine_runtime.so')
    dependencies={}
    native=build_evidence(build,ROOT,dependencies)
    expected={(p['id'],b['id']) for p in native['catalog']['problems'] for b in p['backends'] if b['compiled']}
    available=capabilities(ROOT)
    assert not available['verification_issues'],available['verification_issues']
    verified={(p['id'],b['id']) for p in available['problems'] for b in p['backends'] if b.get('verified')}
    missing=sorted(expected-verified)
    assert not missing,{'compiled_profiles_without_current_evidence':missing}
    device_coverage={p['id']+':'+b['id']:b.get('verified_devices',[])
                     for p in available['problems'] for b in p['backends']
                     if (p['id'],b['id']) in expected and b['device']=='gpu'}
    missing_devices={profile:sorted(set(args.gpu_uuid)-set(devices))
                     for profile,devices in device_coverage.items()
                     if set(args.gpu_uuid)-set(devices)}
    assert not missing_devices,{'gpu_profiles_missing_required_devices':missing_devices}
    workers=native_worker_inventory(build/'libgraphmine_runtime.so',native['catalog'])
    counts={device:sum(b['compiled'] and b['device']==device for p in native['catalog']['problems'] for b in p['backends']) for device in ['cpu','gpu']}
    report={'scope':'Every compiled profile in the combined native extension build; original disabled legacy/C++ cuGraph/cuDF switches are outside this checkpoint.',
            'source_commit':subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
            'build':str(build),'implementation_sha256':native['catalog']['implementation_sha256'],
            'native_library_sha256':sha(build/'libgraphmine_runtime.so'),
            'verified_profiles':counts,'missing_profiles':missing,'verification_issues':[],
            'required_gpu_uuids':args.gpu_uuid,'gpu_device_coverage':device_coverage,
            'native_dependencies':dependencies,'worker_inventory':workers,
            'evidence_sha256':sha(ROOT/'catalog/native_execution_evidence.json'),
            'audit_tool_sha256':sha(__file__)}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({'verified_profiles':counts,'workers':len(workers['binaries']),'output':str(args.output)}))
if __name__=='__main__':main()
