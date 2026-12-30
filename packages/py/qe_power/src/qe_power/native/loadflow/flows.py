"""Terminal powers from branch stamps, including losses."""


def branch_flows(snapshot, voltage):
    results = {}
    for branch in snapshot.branches:
        vi, vj = voltage[branch.i], voltage[branch.j]
        a, b, c, d = branch.stamp
        si = vi * (a * vi + b * vj).conjugate() * snapshot.base_mva
        sj = vj * (c * vi + d * vj).conjugate() * snapshot.base_mva
        results[branch.id] = {"from_mw": float(si.real), "from_mvar": float(si.imag),
                              "to_mw": float(sj.real), "to_mvar": float(sj.imag),
                              "loss_mw": float((si + sj).real)}
    return results
