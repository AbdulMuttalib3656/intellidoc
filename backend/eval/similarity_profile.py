"""Top-1 similarity and top1-top5 margin per question type (for tuning the relevance gate)."""
import statistics
import sys

sys.argv.append("--reuse")
from eval import benchmark as b  # noqa: E402  (sets env + imports app)


def main():
    db, user, df, _ = b.setup_workspace()
    by_cat: dict[str, list[tuple[float, float]]] = {}
    for q in b.make_queries(df):
        sem = b.vector_only_ranked(q.text, 8)
        top = sem[0][1]
        margin = top - sem[min(4, len(sem) - 1)][1]
        by_cat.setdefault(q.category, []).append((top, margin))
    for cat, vals in by_cat.items():
        tops = sorted(v[0] for v in vals)
        margins = sorted(v[1] for v in vals)
        print(f"{cat:14s} top1 min={tops[0]:.3f} p10={tops[len(tops)//10]:.3f} med={statistics.median(tops):.3f} "
              f"max={tops[-1]:.3f} | margin med={statistics.median(margins):.3f} p10={margins[len(margins)//10]:.3f} max={margins[-1]:.3f}")


if __name__ == "__main__":

    main()
