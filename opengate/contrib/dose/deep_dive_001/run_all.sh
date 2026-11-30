#!/bin/bash
# Deep dive 001 (regular navigation): all the simulations, Lu177, one thread per job.
# Run from the work folder, after prepare_data.py and make_ct_variants.py.
# Env: DD001_WORK (see dd001_config.py), PYTHON (default python3), JOBS (parallel
# jobs, default 20). About 14 CPU hours in all, about 2 h on 20 cores.
# 1) gamma_tle timing: 3 CT grids x nested/regular x split/no split, tol 0.05, 1e7
# 2) gamma_tle dose: regular + split, 5e7, seeds 11 12: native tol 0.01-0.5,
#    2.5 and 5 mm CTs (3 resamplings) tol 0.05
# 3) e- timing: 3 CT grids x nested/regular, tol 0.05, 1e8
# 4) e- dose: 5e7, seeds 11 12: native nested 0.05, native regular 0.01 0.05 0.2,
#    2.5 and 5 mm (block mean), 5 mm (nearest) regular 0.05
set -e
H=$(cd "$(dirname "$0")" && pwd)
P=${PYTHON:-python3}
J=${JOBS:-20}
L=${DD001_WORK:-dd001_work}/logs
mkdir -p "$L"
# glibc: keep the freed memory (faster with many threads/jobs)
export MALLOC_MMAP_THRESHOLD_=2000000000 MALLOC_TRIM_THRESHOLD_=4000000000 MALLOC_TOP_PAD_=268435456

run() { xargs -P "$J" -L 1 bash -c "$1" "$P"; }

for g in native s25 s5; do for nav in nested regular; do for sp in --split --no-split; do
  echo "$g $nav $sp"
done; done; done | run '$0 '"$H"'/run_dose.py --mode gamma_tle --grid $1 --nav $2 $3 --tol 0.05 --n 1e7 --seed 1 > '"$L"'/t_$1_$2$3.log 2>&1'
echo "1/4 gamma_tle timing done"

for seed in 11 12; do
  for t in 0.01 0.05 0.2 0.5; do echo "native $t $seed"; done
  for g in s25 s25mean s25nn s5 s5mean s5nn; do echo "$g 0.05 $seed"; done
done | run '$0 '"$H"'/run_dose.py --mode gamma_tle --grid $1 --nav regular --tol $2 --split --n 5e7 --seed $3 > '"$L"'/e_$1_$2_s$3.log 2>&1'
echo "2/4 gamma_tle dose done"

for g in native s25 s5; do for nav in nested regular; do echo "$g $nav"; done; done \
  | run '$0 '"$H"'/run_dose.py --mode e- --grid $1 --nav $2 --split --tol 0.05 --n 1e8 --seed 1 > '"$L"'/ct_$1_$2.log 2>&1'
echo "3/4 e- timing done"

for seed in 11 12; do
  echo "native nested 0.05 $seed"
  for t in 0.01 0.05 0.2; do echo "native regular $t $seed"; done
  for g in s25mean s5mean s5nn; do echo "$g regular 0.05 $seed"; done
done | run '$0 '"$H"'/run_dose.py --mode e- --grid $1 --nav $2 --split --tol $3 --n 5e7 --seed $4 > '"$L"'/ce_$1_$2_$3_s$4.log 2>&1'
echo "4/4 e- dose done"
