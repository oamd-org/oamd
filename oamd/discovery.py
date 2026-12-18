"""Exact research templates. Input is bounded integer data, never executable source."""

import itertools
import tomllib
from datetime import datetime, timezone
from pathlib import Path

import sympy as sp

ROOT = Path(__file__).resolve().parents[1]
DOMAINS = tomllib.loads((ROOT / "configuration/domains.toml").read_text())["domain"]
x, y, z = xyz = sp.symbols("x y z", real=True)


def today():
    return datetime.now(timezone.utc).date().isoformat()


def reproduction(i):
    """Standard algebraic special cases, with background references."""
    entries = [
        (
            "One-step quadratic decay",
            "a x",
            "x^2 - (a*x)^2 = (1-a^2)*x^2",
            "Evaluate V(x)=x^2 before and after the scalar update x' = a*x. Expand the square and factor x^2.",
            "Compute the exact drop in a scalar Lyapunov function.",
            "The identity alone does not assert stability.",
            "S. Boyd, Linear quadratic Lyapunov theory",
            "https://web.stanford.edu/class/ee363/notes/lq-lyap-notes.pdf",
        ),
        (
            "Midpoint gap for the square",
            "x y",
            "(x^2+y^2)/2 - ((x+y)/2)^2 = (x-y)^2/4",
            "Put both terms over 4. The numerator is 2*x^2+2*y^2-(x+y)^2 = x^2-2*x*y+y^2. Factor the square.",
            "Quantify the midpoint convexity gap exactly.",
            "Only the scalar square and equal weights are considered.",
            "S. Boyd and L. Vandenberghe, Convex Optimization",
            "https://web.stanford.edu/~boyd/cvxbook/",
        ),
        (
            "Energy of a triangle",
            "x y z",
            "(x-y)^2+(y-z)^2+(z-x)^2 = 3*(x^2+y^2+z^2)-(x+y+z)^2",
            "Each vertex square occurs twice. The three edges contribute -2*(x*y+y*z+z*x). Expanding the square on the right gives the same expression.",
            "Relate graph edge energy to variation about consensus.",
            "This calculation is for the unweighted three-vertex complete graph.",
            "D. A. Spielman, Graphs, Vectors, and Matrices",
            "https://cs-www.cs.yale.edu/homes/spielman/PAPERS/bull1557.pdf",
        ),
        (
            "Two-channel Haar energy",
            "x y",
            "(x+y)^2+(x-y)^2 = 2*(x^2+y^2)",
            "The sum channel contributes x^2+2*x*y+y^2. The difference channel contributes x^2-2*x*y+y^2. The mixed terms cancel.",
            "Track energy under the unnormalised sum and difference transform.",
            "Two real samples only.",
            "MIT OpenCourseWare, Haar wavelet handout",
            "https://ocw.mit.edu/courses/18-327-wavelets-filter-banks-and-applications-spring-2003/ecc72430047edfe3b4121d333958cc13_Handout9.pdf",
        ),
        (
            "Variance of a sum of two variables",
            "u v a b c",
            "(a+2*c+b)-(u+v)^2 = (a-u^2)+(b-v^2)+2*(c-u*v)",
            "Take u and v as means, a and b as second moments and c as the mixed moment. Expand the squared sum of the means, then group a-u^2, b-v^2 and twice c-u*v.",
            "Expose the covariance correction to variance addition.",
            "Only the algebraic step is formalised. Moment existence and expectation linearity are outside the statement.",
            "ProbabilityCourse, Sums of Random Variables",
            "https://www.probabilitycourse.com/chapter6/6_1_2_sums_random_variables.php",
        ),
    ]
    title, names, formula, proof, goal, limits, ref, url = entries[i]
    # Constants above are trusted. Never parse a string supplied by a worker.
    lhs, rhs = [sp.sympify(t.replace("^", "**")) for t in formula.split("=")]
    if sp.cancel(lhs - rhs) != 0:
        raise ValueError("identity failed")
    return dict(
        id=f"BENCH-{i + 1:02}",
        kind="reproduction",
        domain=DOMAINS[i]["name"],
        title=title,
        statement=f"For all real {names.replace(' ', ', ')}, {formula}.",
        lean_statement=f"∀ {names} : ℝ, {formula}",
        derivation=proof,
        motivation=goal,
        limitations=limits,
        reference=ref,
        url=url,
        novelty="Known elementary identity. Reference provides mathematical context.",
        revision=1,
        date=today(),
        model="Codex, deterministic SymPy and Lean templates",
        tactic=f"intro {names}\n  ring",
    )


class Disproved(Exception):
    pass


def polynomial(rows, *, positive=False):
    """Rows are [weight, x^2, y^2, z^2, xy, xz, yz] for weighted squares."""
    if type(rows) is not list or not 1 <= len(rows) <= 8:
        raise ValueError("expected one to eight squares")
    terms = []
    expression = sp.Integer(0)
    for row in rows:
        if (
            type(row) is not list
            or len(row) != 7
            or any(type(t) is not int or abs(t) > 32 for t in row)
        ):
            raise ValueError("invalid square")
        w, *c = row
        if not w or not any(c) or (positive and w < 0):
            raise ValueError("invalid weight or zero square")
        q = sum(a * b for a, b in zip(c, [x * x, y * y, z * z, x * y, x * z, y * z]))
        expression += w * q**2
        terms.append(f"({w})*({str(q).replace('**', '^')})^2")
    return sp.expand(expression), " + ".join(terms)


def certificate(spec):
    """Prove L >= R by an independently expanded sum of squares for the gap."""
    left, L = polynomial(spec["left"])
    right, R = polynomial(spec["right"], positive=True)
    gap = sp.expand(left - right)
    if not gap:
        raise ValueError("trivial equality")
    witness = None
    for point in itertools.product(range(-2, 3), repeat=3):
        val = gap.subs(dict(zip(xyz, point)))
        if val < 0:
            raise Disproved(f"At {point} gap = {val}")
        if val == 0 and right.subs(dict(zip(xyz, point))) > 0:
            witness = point
    sos, S = polynomial(spec["sos"], positive=True)
    if sp.expand(gap - sos) != 0 or not witness:
        raise ValueError("certificate mismatch or no nonzero saturation witness")
    # The formal proposition places the lower bound on the left.
    formula = f"{R} ≤ {L}"
    point = ", ".join(f"({u} : ℝ)" for u in witness)
    return dict(
        lean_statement=f"∀ x y z : ℝ, {formula}",
        statement=f"For all real x, y, z, {L} >= {R}.",
        optimal_statement="For every real c > 1, some real x, y, z violate the inequality after multiplying its entire right side by c.",
        optimal_lean=f"∀ c : ℝ, 1 < c → ∃ x y z : ℝ, ({L}) < c * ({R})",
        optimal_tactic=f"intro c hc\n  refine ⟨{point}, ?_⟩\n  linarith only [hc]",
        derivation=f"Subtract the right side from the left. Expansion gives {str(gap).replace('**', '^')}. Expanding {S} gives exactly that polynomial. Every coefficient outside a square in this representation is positive. The gap is nonnegative. Equality holds at {witness}, with strictly positive right side. At this same point, multiplying the right side by any c > 1 makes it strictly larger than the left side.",
        tactic=f"intro x y z\n  have h : ({L}) - ({R}) = {S} := by ring\n  apply sub_nonneg.mp\n  rw [h]\n  positivity",
    )


PATH_SPEC = dict(
    left=[[2, 0, 0, 0, 0, 1, -1], [2, 0, 0, -1, 0, 0, 1]],
    right=[[1, 0, 0, -1, 0, 1, 0]],
    sos=[[1, 0, 0, 1, 0, 1, -2]],
)


def path_demo():
    # Search the best integer multiplier for the middle-edge difference.
    a = [0, 0, 0, 0, 1, -1]
    b = [0, 0, -1, 0, 0, 1]
    c = [0, 0, -1, 0, 1, 0]
    failures = []
    for k in range(4, 0, -1):
        spec = dict(left=[[2, *a], [2, *b]], right=[[k, *c]], sos=[[1, 0, 0, 1, 0, 1, -2]])
        try:
            solution = certificate(spec)
        except Disproved as exc:
            failures.append((k, str(exc)))
            continue
        return solution, failures
    raise ValueError("no bound")
