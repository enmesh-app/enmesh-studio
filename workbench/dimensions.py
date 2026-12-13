"""Bounded arithmetic for millimeter dimensions and directed sketch relationships."""

import re

NAME = r"[A-Za-z][A-Za-z0-9_]{0,23}"
TOKEN = re.compile(rf"(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:\s*(?:mm|cm|in))?|{NAME}(?:\.{NAME})?|[-+*/()]")
FIELDS = {"width", "height", "diameter", "gap", "x", "y", "offset", "depth", "wall", "corner", "seat", "recess"}


def number(value, field, lower=-1000):
    if type(value) not in (int, float) or not lower <= value <= 1000:
        raise ValueError(f"{field} must be between {lower} and 1000 mm.")
    return round(value, 6)


class Dimensions:
    def __init__(self, variables, features):
        if not isinstance(variables, dict) or len(variables) > 24:
            raise ValueError("Use at most 24 named dimensions.")
        self.inputs = {}
        self.cache = {}
        self.path = []
        self.sources = {}
        for key, value in variables.items():
            if not isinstance(key, str) or not re.fullmatch(NAME, key):
                raise ValueError("Start each dimension with a letter. Use up to 24 letters, digits or underscores.")
            self.inputs[key] = value
        for feature in features:
            if not isinstance(feature, dict):
                raise ValueError("Provide a feature.")
            if "ref" in feature:
                ref = feature["ref"]
                if not isinstance(ref, str) or not re.fullmatch(r"F[0-9]{1,6}", ref) or ref in self.sources:
                    raise ValueError("Conflicting references. Give each feature a unique F number.")
                self.sources[ref] = feature
                for field in FIELDS.intersection(feature):
                    self.inputs[f"{ref}.{field}"] = feature[field]
        for key in variables:
            self.lookup(key)

    def lookup(self, key):
        if key in self.cache:
            return self.cache[key]
        if key in self.path:
            raise ValueError("Conflicting dimensions form a cycle. " + " → ".join(self.path + [key]))
        if len(self.path) >= 32:
            raise ValueError("Use at most 32 linked dimensions in a chain.")
        if "." in key and not self.sources.get(key.split(".")[0], {}).get("enabled"):
            raise ValueError(f"Missing or suppressed feature for {key}. Restore it or replace the link.")
        if key not in self.inputs:
            raise ValueError(f"Missing dimension {key}. Define it or replace the link.")
        self.path.append(key)
        value = self.resolve(self.inputs[key], key)
        self.path.pop()
        self.cache[key] = value
        return value

    def resolve(self, value, field, lower=-1000):
        if not isinstance(value, str):
            return number(value, field, lower)
        error = ValueError(f"Invalid expression for {field}. Use numbers, mm, cm, in, names and + - * / ( ).")
        if not 1 <= len(value) <= 128:
            raise error
        tokens = TOKEN.findall(value)
        if len(tokens) > 48 or "".join(tokens).replace(" ", "") != value.replace(" ", ""):
            raise error
        pos = 0

        def take():
            nonlocal pos
            if pos == len(tokens):
                raise error
            pos += 1
            return tokens[pos - 1]

        def expression(priority=0):
            token = take()
            if token in ("+", "-"):
                result, units = expression(3)
                if token == "-":
                    result = -result
            elif token == "(":
                result, units = expression()
                if take() != ")":
                    raise error
            elif token[0].isalpha():
                result, units = self.lookup(token), True
            elif token[0].isdigit() or token.startswith("."):
                units = token[-2:] in ("mm", "cm", "in")
                result = float(token[:-2]) * {"mm": 1, "cm": 10, "in": 25.4}[token[-2:]] if units else float(token)
            else:
                raise error
            if not -1e6 <= result <= 1e6:
                raise error
            while pos < len(tokens):
                level = {"+": 1, "-": 1, "*": 2, "/": 2}.get(tokens[pos], 0)
                if level <= priority:
                    break
                op = take()
                right, length = expression(level)
                if op == "*":
                    if units and length:
                        raise ValueError(f"Use a scalar to multiply a length in {field}.")
                    result *= right
                elif op == "/":
                    if length or right == 0:
                        raise ValueError(f"Divide by a nonzero scalar in {field}.")
                    result /= right
                else:
                    result += right if op == "+" else -right
                units = units or length
                if not -1e6 <= result <= 1e6:
                    raise error
            return result, units

        result, _ = expression()
        if pos != len(tokens):
            raise error
        return number(result, field, lower)
