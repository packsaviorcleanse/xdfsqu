# Contributing to ashare-quant-workbench

First off — thanks for taking the time to contribute! 🙌

The following is a set of guidelines for contributing to this project. These are mostly guidelines, not rules. Use your best judgment.

## Code of Conduct

This project and everyone participating in it is governed by our **[CODE_OF_CONDUCT.md](./CODE_OF_CONDUCT.md)**. By participating, you are expected to uphold this code.

## How can I contribute?

### Did you find a bug?

1. **Do a quick search** in [Issues](../../issues) — someone may already have opened one.
2. If you don't find it, open a **new Issue** using the **Bug report** template. Include:
   - exact steps to reproduce,
   - environment (OS, Python version, `uv --version`),
   - relevant logs (trim sensitive tokens before pasting).

### Do you want to fix a bug or add a feature?

**Before writing any code:**

1. Open an Issue describing the proposed change (even if it's yours).
2. **Confirm you have the right to contribute** the code. If you're porting from another project, check its license first (this project is MIT). If your work is proprietary/copyrighted by an employer, **get written permission** before pushing.
3. Once the approach is agreed, implement your change and open a PR.

### Pull Request process

1. Fork the repo and create a branch from `main` (`fix/<issue>-title` or `feat/<topic>`).
2. Make your changes. Keep commits **small and focused**.
3. Run `uv sync && python -m pytest` locally — all tests must pass.
4. Add / update docs (FAQ, architecture notes) if the change is user-visible.
5. Push and open a PR referencing the Issue. The reviewer will merge once CI passes.

> 🚫 **Note:** This fork intentionally keeps **no secrets** in repo history. If you think you've accidentally pushed a real token / IP / webhook, **stop** and alert the maintainers immediately — do not just rewrite and push.

## License

By contributing, you agree that your contributions are licensed under the MIT License (see [LICENSE](./LICENSE)).

---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
