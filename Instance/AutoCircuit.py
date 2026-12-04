import os
import re
import shutil
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
import subprocess
from itertools import repeat
from math import ceil, gcd
import numpy as np
from torch.quasirandom import SobolEngine
from .Circuit import Circuit as _Circuit, default_fom


FAILED_SPEC = -1e10


def _specValue(value):
    try:
        return float(value)
    except ValueError:
        return np.nan


class AutoCircuit(_Circuit):
    def __init__(
        self,
        run_name="",
        deck_path="sample/deck_ts",
        deck_imports=(),
        parallel=True,
        digits=3,
        fom=default_fom,
        post_deck_path=None,
    ):
        with open(deck_path, "r") as file: deck = file.read()
        self.design_structure = self.getDesignStructure(deck)
        self.design_functions = ()
        self.digits = int(digits)
        self.deck_functions = {"": self._makeDeckFunction(deck)}
        spec_names = self.getSpecNames(deck)
        self._deck_columns = np.arange(len(spec_names))
        if post_deck_path is not None:
            with open(post_deck_path, "r") as file: post = file.read()
            self.deck_functions["post_"] = self._makeDeckFunction(post, "post_")
            spec_names += self.getSpecNames(post)
        self._post_columns = np.arange(len(self._deck_columns), len(spec_names))

        self.post_deck_path = post_deck_path
        self.parallel = parallel
        super().__init__(
            sum(self.design_structure.values()),
            spec_names,
            run_name=run_name,
            deck_path=deck_path,
            deck_imports=deck_imports,
            fom=fom,
        )
        if parallel:
            self.evaluateSpecBatch = self.evaluateSpecBatchParallel
            self.postEvaluate = self.postEvaluateParallel
        if post_deck_path is not None:
            self.evaluateDesign = self.evaluateDesignPost


    def getSpecNames(self, deck):
        return tuple(re.findall(r"^\s*echo\s+([A-Za-z0-9_]+)\s+\$&[A-Za-z0-9_]+\s+>{1,2}\s+@SPEC_PATH@\s*$"
                                , deck, re.MULTILINE))

    def getDesignStructure(self, deck):
        structure = {}
        for name, index in re.findall(r"\{([A-Za-z_]+)([0-9]+)\}", deck):
            structure[name] = max(structure.get(name, 0), int(index) + 1)
        return structure

    def _makeDeckFunction(self, deck, prefix=""):
        deck = deck.replace("{", "{{").replace("}", "}}")
        deck = re.sub(
            r"@([A-Za-z0-9_]+)_PATH@",
            lambda m: ("" if m[1].lower() == "param" else prefix) + m[1].lower() + "_{0}",
            deck,
        )
        return deck.format

    def setDesignSpace(self, design_space): # Design Space: (lower, upper, resolution, unit, is_log)
        design_index = 0
        functions = []
        for name, count in self.design_structure.items():
            for parameter_index in range(count):
                parameter = f"{name}{parameter_index}"
                space = design_space[parameter] if parameter in design_space else design_space[name]
                functions.append(self._makeDesignFunction(parameter, design_index, *space))
                design_index += 1
        self.design_functions = tuple(functions)

    def autoFoM(self, k, target=True, weights=True):
        self.design_batch = SobolEngine(self.design_dim).draw_base2(k).numpy()
        self.evaluateSpecBatch()
        columns = self._deck_columns
        valid_spec_columns = tuple(
            self.spec_batch[self.spec_batch[:, i] != FAILED_SPEC, i]
            for i in columns
        )
        assert all(values.size > 0 for values in valid_spec_columns), "autoFoM requires a valid value for every spec"
        if not target:
            target_spec = self.target_spec.copy()
            target_spec[columns] = [values.mean() for values in valid_spec_columns]
            self.setTargetSpec(target_spec)
        if weights:
            spec_min = np.array([values.min() for values in valid_spec_columns])
            spec_max = np.array([values.max() for values in valid_spec_columns])
            pre_weight, post_weight = self.pre_weight.copy(), self.post_weight.copy()
            pre_weight[columns] = 1.0 / np.maximum(self.target_spec[columns] - spec_min, 1e-6)
            post_weight[columns] = 1.0 / np.maximum(spec_max - self.target_spec[columns], 1e-6)
            self.setPreWeight(pre_weight)
            self.setPostWeight(post_weight)

    def _makeDesignFunction(self, name, index, lower, upper, resolution, unit, is_log):
        lower = float(lower)
        upper = float(upper)
        if not lower <= upper or (is_log and lower <= 0):
            raise ValueError(f"{name} requires ordered bounds and a positive lower bound for log scaling")
        unit = str(unit)
        label = f".param {name}="

        if is_log:
            log_lower = np.log10(lower)
            log_span = np.log10(upper) - log_lower

            def scale(v, log_lower=log_lower, log_span=log_span):
                return 10.0 ** (log_lower + v * log_span)

            def unscale(x, log_lower=log_lower, log_span=log_span or 1.0):
                return (np.log10(x) - log_lower) / log_span
        else:
            span = upper - lower

            def scale(v, lower=lower, span=span):
                return lower + v * span

            def unscale(x, lower=lower, span=span or 1.0):
                return (x - lower) / span

        ticks_per_unit = 10 ** self.digits
        lower_ticks = Fraction(str(lower)) * ticks_per_unit
        if resolution is None:
            first_tick, step_ticks = ceil(lower_ticks), 1
        else:
            step = Fraction(str(float(resolution))) * ticks_per_unit
            step_ticks, period = step.numerator, step.denominator
            if step_ticks <= 0:
                raise ValueError(f"{name} resolution must be positive")
            origin = lower_ticks * period
            if origin.denominator != 1:
                raise ValueError(f"{name} has no grid point representable with digits={self.digits}")
            # Use Euler's theorem to invert the step modulo a decimal denominator.
            totient = period
            for prime in (2, 5):
                if period % prime == 0:
                    totient -= totient // prime
            offset = (-origin.numerator * pow(step_ticks, totient - 1, period)) % period
            first_tick = (origin.numerator + offset * step_ticks) // period

        max_index = (Fraction(str(upper)) * ticks_per_unit - first_tick) // step_ticks
        if max_index < 0:
            raise ValueError(f"{name} has no grid point representable with digits={self.digits}")
        first = first_tick / ticks_per_unit
        last = (first_tick + max_index * step_ticks) / ticks_per_unit
        spacing = step_ticks / ticks_per_unit
        common = gcd(gcd(first_tick, step_ticks), ticks_per_unit)
        format_spec = "%d" if common == ticks_per_unit else f"%.{self.digits}f"
        format_parameter = (label + format_spec + unit.replace("%", "%%") + "\n").__mod__
        first_tick, step_ticks, ticks_per_unit = (
            first_tick / common, step_ticks / common, ticks_per_unit / common
        )

        def emit(size):
            v = size[:, index]
            x = np.floor((scale(v.astype(np.float64, copy=False)) - first) / spacing + 0.5)
            x *= step_ticks
            x += first_tick
            x /= ticks_per_unit
            x.clip(first, last, out=x)
            v[:] = unscale(x)
            return tuple(map(format_parameter, x))

        def from_index(index):
            return unscale((first_tick + step_ticks * index) / ticks_per_unit)

        emit.grid = max_index, from_index
        return emit

    def setSizeFromDesignBatch(self): pass
    def renormalizeDesignBatch(self): pass

    def writeCircuit(self, folder="temp"):
        size = self.design_batch
        blocks = tuple(emit(size) for emit in self.design_functions)
        for i in range(self.batch_size):
            with open(os.path.join(folder, f"param_{i}"), "w") as file:
                file.write("".join(block[i] for block in blocks))

    def evaluateSpec(self, i, folder="temp"):
        path = os.path.join(folder, f"spec_{i}")
        if os.path.isfile(path):
            with open(path, "rb") as file:
                values = np.loadtxt(
                    file, usecols=1, max_rows=len(self._deck_columns), ndmin=1, converters={1: _specValue}
                )
            failed = ~np.isfinite(values)
            if failed.any():
                values[failed] = FAILED_SPEC
                with open(path, "w") as file:
                    file.writelines(f"{name} {value}\n" for name, value in zip(self.spec_names, values))
            self.spec_batch[i, self._deck_columns] = values
        else:
            self.handleMissingSpec(i, folder)

    def evaluatePostSpec(self, i, folder="temp"):
        path = os.path.join(folder, f"post_spec_{i}")
        specs = {}
        if os.path.isfile(path):
            with open(path, "r") as file:
                specs = dict(line.split() for line in file if line.strip())
        names = (self.spec_names[column] for column in self._post_columns)
        values = np.array([_specValue(specs.get(name, "nan")) for name in names])
        values[~np.isfinite(values)] = FAILED_SPEC
        self.spec_batch[i, self._post_columns] = values

    def handleMissingSpec(self, i, folder):
        self.spec_batch[i, self._deck_columns] = FAILED_SPEC
        error_folder = os.path.join(folder, "error")
        shutil.copyfile(os.path.join(folder, f"param_{i}"), os.path.join(error_folder, f"param_{len(os.listdir(error_folder))}_{i}"))
        if self.post_deck_path is None:
            with open(os.path.join(folder, f"spec_{i}"), "w") as file:
                file.writelines(f"{name} {FAILED_SPEC}\n" for name in self.spec_names)

    def calculateFoM(self):
        if self.post_deck_path is None or self.fom is not default_fom:
            return super().calculateFoM()

        columns = self._deck_columns
        margins = self.spec_batch[:, columns] - self.target_spec[columns]
        pre = np.minimum(margins, 0.0) @ self.pre_weight[columns]
        indices = np.flatnonzero(pre == 0.0)
        post_floor = -0.1
        self.fom_batch = pre + post_floor
        if indices.size:
            self.postEvaluate(indices)
            specs = self.spec_batch[indices]
            scores = default_fom(specs, self.target_spec, self.pre_weight, self.post_weight)
            scores[np.any(specs[:, self._post_columns] == FAILED_SPEC, axis=1)] = post_floor
            self.fom_batch[indices] = np.maximum(scores, post_floor)

    def evaluateDesignPost(self):
        super().evaluateDesign()
        for i, row in enumerate(self.spec_batch):
            with open(os.path.join(self.temp_folder, f"spec_{i}"), "w") as file:
                for name, value in zip(self.spec_names, row):
                    file.write(f"{name} {'' if value == -np.inf else value}\n")

    def postEvaluate(self, indices):
        for i in indices: self.postSimulateEvaluate(i)

    def postSimulateEvaluate(self, i):
        path = os.path.join(self.temp_folder, f"post_spec_{i}")
        if os.path.isfile(path): os.remove(path)
        self.simulateCircuit(f"post_{i}")
        self.evaluatePostSpec(i, self.temp_folder)

    def reserveDesignBatch(self):
        batch_size = self.design_batch.shape[0]
        if self.batch_size != batch_size:
            for prefix, render in self.deck_functions.items():
                for i in range(self.batch_size, batch_size):
                    path = os.path.join(self.temp_folder, f"{prefix}{i}")
                    if not os.path.exists(path):
                        with open(path, "w", buffering=1024*1024) as file: file.write(render(i))
            self.batch_size = batch_size
            self.spec_batch = np.empty((self.batch_size, self.spec_dim), dtype=np.float64)
            self.fom_batch = np.empty(self.batch_size, dtype=np.float64)

        self.spec_batch[:, self._post_columns] = -np.inf
        for i in range(self.batch_size):
            path = os.path.join(self.temp_folder, f"spec_{i}")
            if os.path.isfile(path): os.remove(path)

    def testDeck(self):
        size = np.array([[0.0] * self.design_dim, [1.0] * self.design_dim])
        blocks = tuple(emit(size) for emit in self.design_functions)
        for i, name in enumerate(("low", "high")):
            with open(os.path.join(self.temp_folder, f"param_{name}"), "w") as file:
                file.write("".join(block[i] for block in blocks))
            for prefix, render in self.deck_functions.items():
                path = os.path.join(self.temp_folder, f"{prefix}{name}")
                with open(path, "w") as file: file.write(render(name))
                subprocess.Popen((self.simulator, f"{prefix}{name}"), cwd=self.temp_folder).wait()


# Only used for parallel evaluation
    def writeSimulateEvaluate(self, i, blocks):
        with open(os.path.join(self.temp_folder, f"param_{i}"), "w") as file:
            file.write("".join(block[i] for block in blocks))
        self.simulateCircuit(i)
        self.evaluateSpec(i, self.temp_folder)

    def evaluateSpecBatchParallel(self):
        self.reserveDesignBatch()
        size = self.design_batch
        blocks = tuple(emit(size) for emit in self.design_functions)
        with ThreadPoolExecutor() as executor:
            for _ in executor.map(self.writeSimulateEvaluate, range(self.batch_size), repeat(blocks)): pass

    def postEvaluateParallel(self, indices):
        with ThreadPoolExecutor() as executor:
            for _ in executor.map(self.postSimulateEvaluate, indices): pass



