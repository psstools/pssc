#!/bin/bash
# Run each bench test with the generated model (+pssvm.impl=gen), in pyvm
# (+pssvm.impl=vm) and, when its image is built, on the C engine
# (+pssvm.impl=vm on the native simv), and check all make the same bus accesses at the same times
# (tests compared by channel: or the same accesses per address, see `same`).
#
#   . ./env.sh; dfm run tests     # builds the images
#   dfm run uvm.tests-native      # builds the pyvm image; and the native images
#   ./vm_cmp.sh [tlm|wb|rtl ...]  # default: all three
#
# The pyvm run uses the flow's pyvm image (pss.op-model-vm-img); the native run
# uses the simv and image the native flow built. On rtl, par_xfer (both channels from one
# PSS call) is checked pyvm against native (see below). Logs go to rundir/vm_cmp/.
set -u
cd "$(dirname "$0")"
: "${PSSC_ROOT:?source env.sh first}"
out=rundir/vm_cmp
mkdir -p $out
# The pyvm image the flow built (its exports are those the typed SV API in the
# simv was generated from; a plain `pssc build` here would lack them).
img=$PWD/rundir/fw-wb-dma.pss.op-model-vm-img/wb_dma_c.zbc
[ -f $img ] || { echo "no pyvm image $img: dfm run uvm.tests-vm (or uvm.tests-native) first"; exit 1; }
nimg=$PWD/rundir/fw-wb-dma.pss.op-model-native-img/wb_dma_c.zbc
pp=$(PYTHONPATH=$PSSC_ROOT/src $PSSC_PYTHON -m pssc sv-pssvm-path --py)

declare -A tests=(
  [tlm]="sw_copy arb arb_eq err hol hw_hs"
  [wb]="sw_copy arb arb_eq err"
  [rtl]="sw_copy arb arb_eq err")
# The reference-compare plusargs each test gets in tests/uvm/flow.yaml.
declare -A pa=(
  [arb]="+wb_dma.cmp_by_channel=1 +wb_dma.cmp_order=0" [arb_eq]="+wb_dma.cmp_by_channel=1 +wb_dma.cmp_order=0"
  [err]="+wb_dma.cmp_by_channel=1" [hol]="+wb_dma.cmp=0" [hw_hs]="+wb_dma.cmp=0" [sw_copy]="")
# Same bus: identical, or (tests compared by channel) the same accesses per
# address in the same order. Overlapping channels' requests may reach the bus
# in either order when they meet in one time step; each channel's are ordered.
same() {
  cmp -s $1 $2 && return 0
  [[ ${pa[$t]} == *wb_dma.cmp_by_channel=1* ]] || return 1
  cmp -s <(awk '{print $4, $3, $5}' $1 | sort -s -k1,1) \
         <(awk '{print $4, $3, $5}' $2 | sort -s -k1,1) && echo " (per address)"
}
fail=0
for top in ${@:-tlm wb rtl}; do
  simv=$PWD/rundir/fw-wb-dma.uvm.sim-img.$top.opt/dv.uvm.tb-img.sim-img/obj_dir/simv
  nsimv=$PWD/rundir/fw-wb-dma.uvm.sim-img.$top.native/dv.uvm.tb-img.sim-img/obj_dir/simv
  impls="gen vm"; [ -x $nsimv ] && impls="gen vm native"
  for t in ${tests[$top]}; do
    for impl in $impls; do
      d=$out/$top-$t-$impl; mkdir -p $d
      s=$simv; i=$img; [ $impl = native ] && { s=$nsimv; i=$nimg; }
      (cd $d && PYHDL_IF_PYTHON=$PSSC_PYTHON PYTHONPATH=$pp PSSC_NO_DAEMON=1 \
         timeout ${VM_CMP_TIMEOUT:-300} $s +UVM_TESTNAME=wb_dma_${t}_test ${pa[$t]} +pssvm.impl=${impl/native/vm} \
         +pssvm.img=$i +wb_dma.bus_log=1 > sim.log 2>&1)
      grep '^PSSBUS' $d/sim.log > $d/bus.txt
    done
    g=$out/$top-$t-gen; v=$out/$top-$t-vm
    if ! grep -q 'TEST PASSED' $v/sim.log; then r="FAIL (vm test failed: $v/sim.log)"
    elif ! grep -q 'TEST PASSED' $g/sim.log; then r="FAIL (gen test failed: $g/sim.log)"
    elif ! m=$(same $g/bus.txt $v/bus.txt); then r="FAIL (bus differs: diff $g/bus.txt $v/bus.txt)"
    else r="PASS ($(wc -l < $v/bus.txt) accesses)$m"; fi
    n=$out/$top-$t-native
    if [[ $impls == *native* && $r == PASS* ]]; then
      if ! grep -q 'TEST PASSED' $n/sim.log; then r="FAIL (native test failed: $n/sim.log)"
      elif ! m=$(same $g/bus.txt $n/bus.txt); then r="FAIL (bus differs: diff $g/bus.txt $n/bus.txt)"
      else r="$r, native same$m"; fi
    fi
    case $r in FAIL*) fail=1;; esac
    echo "$top $t: $r"
  done
done
# par_xfer: both channels from ONE PSS call (a `parallel`); there is no
# generated model of it, so pyvm is checked against the C engine (both keep
# requests from both branches outstanding at once): each must interleave
# the channels' accesses, and each channel (CSR bank 0x20 / 0x40) must make the
# same accesses in the same order with the same written values. Read values
# may differ: a poll can land before or after the hardware sets a bit.
chan() { awk '{a=strtonum("0x"$4); print (a>=0x40)?1:0, $3, $4, ($3=="W")?$5:"-"}' $1 | sort -s -k1,1; }
# Overlap: channel 1 is programmed before channel 0 is enabled (CSR 0x20
# written with CH_EN, bit 0), so both branches' requests were in flight.
interleaved() { awk '$4=="00000020" && $3=="W" && strtonum("0x"$5)%2 {exit 1}
  strtonum("0x"$4)>=0x40 {f=1; exit 0} END {exit !f}' $1; }
for top in ${@:-tlm wb rtl}; do
  [ $top = rtl ] || continue
  nsimv=$PWD/rundir/fw-wb-dma.uvm.sim-img.$top.native/dv.uvm.tb-img.sim-img/obj_dir/simv
  [ -x $nsimv ] || continue
  t=par_xfer
  for impl in vm native; do
    d=$out/$top-$t-$impl; mkdir -p $d
    s=$PWD/rundir/fw-wb-dma.uvm.sim-img.$top.opt/dv.uvm.tb-img.sim-img/obj_dir/simv; i=$img
    [ $impl = native ] && { s=$nsimv; i=$nimg; }
    (cd $d && PYHDL_IF_PYTHON=$PSSC_PYTHON PYTHONPATH=$pp PSSC_NO_DAEMON=1 \
       timeout ${VM_CMP_TIMEOUT:-300} $s +UVM_TESTNAME=wb_dma_${t}_test +wb_dma.cmp_by_channel=1 +wb_dma.cmp_order=0 \
       +pssvm.impl=${impl/native/vm} +pssvm.img=$i +wb_dma.bus_log=1 > sim.log 2>&1)
    grep '^PSSBUS' $d/sim.log > $d/bus.txt
  done
  v=$out/$top-$t-vm/bus.txt; n=$out/$top-$t-native/bus.txt
  if ! grep -q 'TEST PASSED' $out/$top-$t-vm/sim.log; then r="FAIL (vm test failed)"
  elif ! grep -q 'TEST PASSED' $out/$top-$t-native/sim.log; then r="FAIL (native test failed)"
  elif ! interleaved $v; then r="FAIL (vm channels did not overlap: $v)"
  elif ! cmp -s <(chan $v) <(chan $n); then r="FAIL (per-channel order differs: diff $v $n)"
  else r="PASS ($(wc -l < $v) accesses, vm channels overlap, per-channel order same as native)"; fi
  case $r in FAIL*) fail=1;; esac
  echo "$top $t: $r"
done
exit $fail
