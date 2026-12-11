import numpy as np

from pymoo.algorithms.moo.nsga2 import NSGA2
from pymoo.core.problem import ElementwiseProblem
from pymoo.optimize import minimize

from routing_prototype.astar_router import astar_route
from routing_prototype.cost_model import route_metrics


class RouteWeightProblem(ElementwiseProblem):
    """
    NSGA-II searches for A* weight combinations.

    Decision variables:
      x0 = fuel weight
      x1 = time weight
      x2 = weather weight
      x3 = risk weight

    Objectives:
      f0 = fuel
      f1 = travel time
      f2 = risk
      f3 = CII proxy
      f4 = negative safety (because pymoo minimizes)
    """

    def __init__(
        self,
        grid,
        start,
        goal,
        ship_speed_kn,
        ship_draft_m,
        load_fraction,
    ):
        super().__init__(
            n_var=4,
            n_obj=5,
            n_ieq_constr=0,
            xl=np.array([0.1, 0.1, 0.1, 0.1]),
            xu=np.array([5.0, 5.0, 5.0, 5.0]),
        )

        self.grid = grid
        self.start = start
        self.goal = goal
        self.ship_speed_kn = ship_speed_kn
        self.ship_draft_m = ship_draft_m
        self.load_fraction = load_fraction

        self.cache = {}

    def _evaluate(self, x, out, *args, **kwargs):
        weights = tuple(round(float(v), 4) for v in x)

        if weights not in self.cache:
            route = astar_route(
                self.grid,
                self.start,
                self.goal,
                self.ship_speed_kn,
                self.ship_draft_m,
                self.load_fraction,
                weight_fuel=weights[0],
                weight_time=weights[1],
                weight_weather=weights[2],
                weight_risk=weights[3],
            )

            if route is None:
                # Large penalty if no feasible route exists.
                values = [1e6, 1e6, 1e6, 1e6, 1e6]
            else:
                metrics = route_metrics(
                    self.grid,
                    route,
                    ship_heading_deg=0.0,
                    ship_speed_kn=self.ship_speed_kn,
                    ship_draft_m=self.ship_draft_m,
                    load_fraction=self.load_fraction,
                )

                values = [
                    metrics["fuel_tons"],
                    metrics["time_hours"],
                    metrics["risk_score"],
                    metrics["cii_proxy"],
                    -metrics["safety_score"],
                ]

            self.cache[weights] = (route, values)

        _, values = self.cache[weights]
        out["F"] = np.array(values, dtype=float)


def run_nsga2(
    grid,
    start,
    goal,
    ship_speed_kn,
    ship_draft_m,
    load_fraction,
    pop_size=20,
    generations=15,
    seed=7,
):
    problem = RouteWeightProblem(
        grid,
        start,
        goal,
        ship_speed_kn,
        ship_draft_m,
        load_fraction,
    )

    algorithm = NSGA2(
        pop_size=pop_size,
        eliminate_duplicates=True,
    )

    result = minimize(
        problem,
        algorithm,
        termination=("n_gen", generations),
        seed=seed,
        verbose=False,
    )

    solutions = []

    if result.X is None or result.F is None:
        return solutions

    for x, f in zip(result.X, result.F):
        weights = tuple(round(float(v), 4) for v in x)
        route, _ = problem.cache.get(weights, (None, None))

        if route is None:
            continue

        metrics = route_metrics(
            grid,
            route,
            ship_heading_deg=0.0,
            ship_speed_kn=ship_speed_kn,
            ship_draft_m=ship_draft_m,
            load_fraction=load_fraction,
        )

        solutions.append({
            "weights": weights,
            "route": route,
            "metrics": metrics,
        })

    # Remove duplicate routes.
    unique = {}
    for item in solutions:
        key = tuple(item["route"])
        unique[key] = item

    return list(unique.values())
