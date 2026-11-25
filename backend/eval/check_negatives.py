"""Which unanswerable questions still return results, and through which signal."""
# isort: skip_file
import sys

sys.argv.append("--reuse")
# benchmark must be imported first: it sets env vars before app settings load
from eval import benchmark as b  # noqa: E402
from eval.dataset import NEGATIVES  # noqa: E402

from app.services.retrieval import RetrievalStats, retrieve  # noqa: E402


def main():
    db, user, _, _ = b.setup_workspace()
    for q in NEGATIVES:
        st = RetrievalStats()
        res = retrieve(db, q, user, stats=st)
        if res:
            print(f"{q!r}: {len(res)} hits, top={res[0].source_location} via {res[0].match_type}; "
                  f"kw={st.keyword_hits} sem={st.semantic_hits} {st.signals}")


if __name__ == "__main__":
    main()
