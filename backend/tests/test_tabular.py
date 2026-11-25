import uuid

import pandas as pd
import pytest

from app.services.tabular import (
    PlanError,
    Table,
    execute_plan,
    heuristic_plan,
    is_analytic_question,
    to_number,
    validate_plan,
)


@pytest.fixture
def table():
    df = pd.DataFrame(
        {
            "Name": ["Ravi", "Anita", "John", "Priya", "Arjun", "Meera"],
            "Department": ["Engineering", "Sales", "Engineering", "Sales", "HR", "Engineering"],
            "Salary": ["95,000", "62000", "$105,000", "58000", "51000", "88000"],
            "Joined": ["2019-04-01", "2021-07-15", "2018-01-10", "2022-03-01", "2020-11-20", "2023-02-14"],
        }
    )
    return Table(key="t1", document_id=uuid.uuid4(), filename="staff.xlsx", sheet="People", columns=list(df.columns), df=df)


def test_to_number_handles_currency_commas_and_parentheses():
    s = to_number(pd.Series(["1,200", "$3.50", "(40)", "n/a", "₹ 7,000"]))
    assert s.tolist()[:3] == [1200, 3.5, -40]
    assert pd.isna(s[3])
    assert s[4] == 7000


@pytest.mark.parametrize(
    "q,expected",
    [
        ("How many employees are in Sales?", True),
        ("What is the average salary?", True),
        ("Which department has the most people?", True),
        ("Show details of Ravi Kumar", False),
        ("What is his phone number?", False),
    ],
)
def test_analytic_intent(q, expected):
    assert is_analytic_question(q) is expected


def run(q, table):
    planned = heuristic_plan(q, [table])
    assert planned is not None, q
    return execute_plan(*planned)


def test_count_with_value_filter(table):
    ans = run("How many people work in Engineering?", table)
    assert ans.value == 3 and ans.rows_matched == 3


def test_average_with_filter(table):
    assert run("average salary in sales", table).value == 60000


def test_sum_grouped(table):
    ans = run("total salary by department", table)
    assert ans.groups[0] == ("Engineering", 288000.0)
    assert dict(ans.groups)["HR"] == 51000.0


def test_max_returns_the_record(table):
    ans = run("Who has the highest salary?", table)
    assert ans.value == 105000
    assert ans.example_rows[0]["Name"] == "John"


def test_numeric_comparison(table):
    ans = run("How many employees have a salary over 90000?", table)
    assert ans.value == 2


def test_at_least_is_a_filter_not_a_min(table):
    ans = run("How many employees are paid at least 95000?", table)
    assert ans.plan.metric == "count" and ans.value == 2


def test_plural_column_mention(table):
    t = table
    t.df["City"] = ["Pune", "Pune", "Delhi", "Goa", "Pune", "Delhi"]
    t.columns = list(t.df.columns)
    assert run("How many unique cities are there?", t).value == 3


def test_identifier_like_columns_are_not_measures(table):
    table.df["Phone"] = ["98450 12345"] * 6
    table.columns = list(table.df.columns)
    # "earn" implies Salary even though Phone is also numeric-looking
    assert run("How many people earn more than 90000?", table).value == 2


def test_which_group_has_the_most(table):
    ans = run("Which department has the most employees?", table)
    assert ans.groups == [("Engineering", 3)]


def test_llm_plan_is_validated_and_columns_are_case_insensitive(table):
    plan, t = validate_plan(
        {"table": "t1", "metric": "AVG", "column": "salary", "filters": [{"column": "department", "op": "eq", "value": "sales"}]},
        [table],
    )
    assert plan.column == "Salary" and plan.filters[0].column == "Department"
    assert execute_plan(plan, t).value == 60000


@pytest.mark.parametrize(
    "bad",
    [
        {"table": "nope", "metric": "count"},
        {"table": "t1", "metric": "drop_table"},
        {"table": "t1", "metric": "sum", "column": "Password"},
        {"table": "t1", "metric": "count", "filters": [{"column": "Salary", "op": "regex", "value": ".*"}]},
    ],
)
def test_invalid_plans_are_rejected(bad, table):
    with pytest.raises(PlanError):
        validate_plan(bad, [table])


def test_date_comparison(table):
    plan, t = validate_plan(
        {"table": "t1", "metric": "count", "filters": [{"column": "Joined", "op": "gt", "value": "2021-01-01"}]}, [table]
    )
    assert execute_plan(plan, t).value == 3


def test_markdown_mentions_scope(table):
    md = run("average salary in sales", table).markdown()
    assert "**60,000**" in md
    assert "2 of 6 rows in staff.xlsx (People)" in md
