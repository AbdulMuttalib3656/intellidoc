"""
Synthetic, seeded evaluation workspace: an employee directory CSV and a
policy handbook PDF, plus labelled questions for each.

Everything is generated from a fixed seed so results are reproducible.
"""
import random
from dataclasses import dataclass, field

import fitz
import pandas as pd

SEED = 7

FIRST = """Aarav Aditi Akash Ananya Arjun Bhavna Chetan Deepa Dev Divya Farhan Gauri Harish Isha Jatin Kavya Kiran
Lakshmi Manoj Meera Mohit Nandini Neha Nikhil Pooja Pranav Priya Rahul Rekha Rohan Sahil Sana Shreya Siddharth Sneha
Suresh Tanvi Tarun Uma Varun Vidya Vikram Yash Zoya Daniel Emma Grace Liam Maria Noah Olivia Ethan Sofia Lucas Chloe
Ryan Hannah Omar Leila""".split()
LAST = """Agarwal Bhat Chatterjee Das Desai Fernandes Gill Gupta Hegde Iyer Jain Joshi Kapoor Khan Kulkarni Kumar Menon
Mehta Mishra Nair Naidu Pandey Patel Pillai Rao Reddy Saxena Sen Shah Sharma Shetty Singh Sinha Thomas Varma Verma
Walia Yadav Zachariah Brown Clarke Dsouza Evans Fischer Garcia Hughes Ito Kim Lopez Martin Novak Okafor Park Rossi
Silva Tanaka Weber Young""".split()
DEPARTMENTS = ["Engineering", "Sales", "Marketing", "Finance", "HR", "Operations", "Support", "Legal"]
CITIES = ["Bengaluru", "Mumbai", "Pune", "Hyderabad", "Chennai", "Delhi", "Kolkata", "Ahmedabad", "Jaipur", "Kochi"]
BASE_SALARY = {"Engineering": 110000, "Sales": 70000, "Marketing": 72000, "Finance": 85000, "HR": 60000,
               "Operations": 65000, "Support": 52000, "Legal": 95000}

# One section per page, so the ground truth for a policy question is a page number.
HANDBOOK = [
    ("Annual Leave",
     "Every full-time employee is entitled to 24 days of paid annual leave per calendar year, accrued monthly. "
     "Up to 10 unused days can be carried forward into the next year; anything beyond that lapses on 31 March. "
     "Leave must be requested through the HR portal at least five working days in advance.",
     ["How many vacation days do I get each year?", "Can I roll over holidays I didn't use?",
      "How far ahead do I need to apply for time off?"]),
    ("Sick Leave",
     "Employees receive 12 days of paid sick leave a year. A medical certificate is required for absences longer "
     "than two consecutive days. Sick leave cannot be carried forward or encashed.",
     ["What is the allowance for days off when I'm ill?", "When do I need a doctor's note?",
      "Can unused sick days be converted to cash?"]),
    ("Parental Leave",
     "Birth mothers receive 26 weeks of fully paid maternity leave. Fathers and adoptive parents receive four weeks "
     "of paid paternity leave, to be taken within six months of the birth or adoption.",
     ["How long is maternity leave?", "How much time off do new dads get?",
      "What happens when an employee adopts a child?"]),
    ("Remote Work",
     "Employees may work from home up to three days a week with their manager's approval. Core collaboration hours "
     "are 11am to 4pm IST, during which everyone is expected to be reachable on chat.",
     ["Can I work from home?", "Which hours must I be online?", "How many days a week can I be remote?"]),
    ("Travel and Expenses",
     "Business travel must be booked through the company travel desk. Economy class is standard for flights under "
     "six hours. Hotel stays are capped at INR 7,500 per night in metro cities. Claims must be filed within 30 days.",
     ["Can I fly business class?", "What is the limit for hotel rooms?",
      "What's the deadline for submitting reimbursement claims?"]),
    ("Learning Budget",
     "Each employee has an annual learning budget of INR 40,000 that can be spent on courses, certifications, books "
     "and conference tickets. Unspent budget does not roll over. Requests above the budget need director approval.",
     ["How much money is available for training?", "Can I use company funds for a certification exam?",
      "Does the education allowance carry forward?"]),
    ("Performance Reviews",
     "Performance reviews happen twice a year, in April and October. Ratings use a five-point scale. Salary "
     "revisions are announced after the April cycle and take effect from 1 July.",
     ["When are appraisals held?", "When do pay raises kick in?", "What scale is used for ratings?"]),
    ("Code of Conduct",
     "Employees must not accept gifts worth more than INR 5,000 from vendors or clients. Conflicts of interest must "
     "be disclosed to the compliance team in writing. Harassment of any kind leads to disciplinary action.",
     ["Can I accept a present from a supplier?", "Who do I tell about a conflict of interest?",
      "What happens if someone harasses a colleague?"]),
    ("IT Security",
     "Passwords must be at least 12 characters and are rotated every 90 days. Multi-factor authentication is "
     "mandatory for email and VPN. Lost laptops must be reported to the IT helpdesk within 24 hours.",
     ["How long does my password need to be?", "Is two-factor login required?",
      "What should I do if my laptop is stolen?"]),
    ("Health Insurance",
     "The company provides group health insurance covering the employee, spouse, two children and parents, with a "
     "sum insured of INR 5 lakh per family. Pre-existing conditions are covered from day one.",
     ["Are my parents covered by medical insurance?", "What is the insurance cover amount?",
      "Are existing illnesses included in the health plan?"]),
    ("Notice Period",
     "The notice period is 60 days for all employees after confirmation and 15 days during probation. Unused annual "
     "leave may be adjusted against the notice period with manager approval.",
     ["How much notice do I have to give before quitting?", "What is the notice period while on probation?",
      "Can I use remaining leave to shorten my notice?"]),
    ("Referral Bonus",
     "Employees who refer a candidate who is hired receive a referral bonus of INR 50,000, paid after the new hire "
     "completes three months. Referrals for leadership roles earn INR 1,00,000.",
     ["What reward do I get for recommending a friend who joins?", "When is the referral payout made?",
      "Is the bonus different for senior hires?"]),
]

NEGATIVES = [
    "What is the capital of Australia?", "Who won the 2018 football world cup?", "What is the stock price of Tesla?",
    "How do I bake sourdough bread?", "What's the weather in London tomorrow?", "Explain quantum entanglement",
    "Who wrote Pride and Prejudice?", "What is the speed of light?", "Recommend a good sci-fi movie",
    "How tall is Mount Everest?", "What is the population of Japan?", "Translate hello into Spanish",
    "What is the boiling point of water in Kelvin?", "Who painted the Mona Lisa?", "How do vaccines work?",
    "What is the best programming language for games?", "When did the Roman empire fall?",
    "How many planets are in the solar system?", "What is bitcoin mining?", "Give me a pasta recipe",
    "What is the GDP of Germany?", "Who is the CEO of Microsoft?", "How do I fix a flat bicycle tyre?",
    "What is photosynthesis?", "Which team won the last IPL?", "How far is the moon from earth?",
    "What languages are spoken in Switzerland?", "What does DNA stand for?", "How do airplanes stay in the air?",
    "What is the tallest building in Dubai?",
]


# Held-out questions: written after tuning finished and never used to pick any
# threshold. Same handbook pages, new wording; new off-topic questions.
HOLDOUT_POLICY = {
    1: ["What's my yearly paid leave entitlement?", "Do unused leave days expire?"],
    2: ["How many paid sick days are there?", "Is a medical certificate needed for a one-day absence?"],
    3: ["What leave do adoptive parents get?", "How many weeks off for a new mother?"],
    4: ["Is hybrid working allowed?", "What are the core collaboration hours?"],
    5: ["Who books flights for business trips?", "Is there a cap on hotel costs in big cities?"],
    6: ["Can I buy books with the learning allowance?", "Who approves training spend above the limit?"],
    7: ["How often do performance reviews happen?", "When are salary revisions announced?"],
    8: ["What is the maximum gift value I can accept?", "How should conflicts of interest be reported?"],
    9: ["How often must passwords be changed?", "Is MFA needed for VPN?"],
    10: ["Who is covered under the group medical policy?", "What is the family sum insured?"],
    11: ["What notice must confirmed employees serve?", "Can leave be adjusted against notice?"],
    12: ["How much is the employee referral bonus?", "What do I get for referring a leadership candidate?"],
}
HOLDOUT_NEGATIVES = [
    "Who discovered penicillin?", "What is the chemical symbol for gold?", "How do I learn to play guitar?",
    "What year did the Berlin wall fall?", "What is the largest ocean?", "Best time to visit Goa?",
    "How many bones are in the human body?", "Who invented the telephone?", "What is machine learning?",
    "What is the exchange rate of USD to EUR?", "How do I make cold brew coffee?", "What causes earthquakes?",
    "Who is the prime minister of Canada?", "What is the plot of Hamlet?", "How do solar panels work?",
    "What is the national animal of Scotland?", "How long does it take to boil an egg?",
    "What's a good workout for beginners?", "Who composed the Four Seasons?", "What is inflation?",
]


@dataclass
class Query:
    category: str
    text: str
    # expected target: ("row", employee_id) or ("page", n) or None for unanswerable
    target: tuple | None
    meta: dict = field(default_factory=dict)


def make_employees(n: int = 2000) -> pd.DataFrame:
    rng = random.Random(SEED)
    names = rng.sample([(f, last) for f in FIRST for last in LAST], n)
    rows = []
    for i, (first, last) in enumerate(names):
        dept = rng.choice(DEPARTMENTS)
        salary = int(round(BASE_SALARY[dept] * rng.uniform(0.7, 1.6), -2))
        rows.append(
            {
                "Employee ID": f"E{1000 + i}",
                "Name": f"{first} {last}",
                "Department": dept,
                "City": rng.choice(CITIES),
                "Salary": str(salary),
                "Email": f"{first.lower()}.{last.lower()}@acme-corp.in",
                "Phone": f"9{rng.randint(1000, 9999)} {rng.randint(10000, 99999)}",
                "Joining Date": f"20{rng.randint(12, 24):02d}-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d}",
            }
        )
    return pd.DataFrame(rows)


def make_handbook_pdf(path: str) -> None:
    doc = fitz.open()
    for title, body, _ in HANDBOOK:
        page = doc.new_page()
        page.insert_textbox(fitz.Rect(60, 60, 540, 800), f"{title}\n\n{body}", fontsize=11)
    doc.save(path)
    doc.close()


def _typo(word: str, rng: random.Random) -> str:
    i = rng.randint(1, len(word) - 2)
    return word[:i] + word[i + 1] + word[i] + word[i + 2 :]  # swap two adjacent letters


def make_queries(df: pd.DataFrame, holdout: bool = False) -> list[Query]:
    if holdout:
        return make_holdout_queries(df)
    rng = random.Random(SEED + 1)
    q: list[Query] = []
    sample = df.sample(n=300, random_state=SEED)
    it = iter(sample.itertuples(index=False))

    id_templates = ["What is the phone number of {id}?", "Show the record for employee {id}", "Which department is {id} in?",
                    "{id}", "email address for {id}"]
    for _ in range(100):
        r = next(it)
        q.append(Query("id_lookup", rng.choice(id_templates).format(id=r[0]), ("row", r[0])))

    name_templates = ["Show details of {n}", "What is {n}'s email?", "Which city does {n} work in?",
                      "When did {n} join?", "phone number of {n}"]
    for _ in range(100):
        r = next(it)
        q.append(Query("name_lookup", rng.choice(name_templates).format(n=r[1]), ("row", r[0])))

    for _ in range(50):
        r = next(it)
        if rng.random() < 0.5:
            q.append(Query("reverse_lookup", f"Whose phone number is {r[6]}?", ("row", r[0])))
        else:
            q.append(Query("reverse_lookup", f"Who has the email {r[5]}?", ("row", r[0])))

    for _ in range(50):
        r = next(it)
        first, last = r[1].split(" ", 1)
        q.append(Query("typo_name", f"Show details of {first} {_typo(last, rng)}", ("row", r[0])))

    for page, (_title, _body, questions) in enumerate(HANDBOOK, start=1):
        for text in questions:
            q.append(Query("policy", text, ("page", page)))

    for text in NEGATIVES:
        q.append(Query("unanswerable", text, None))
    return q


def make_holdout_queries(df: pd.DataFrame) -> list[Query]:
    rng = random.Random(SEED + 100)
    q: list[Query] = []
    # different rows from the tuning sample
    tuned = set(df.sample(n=300, random_state=SEED)["Employee ID"])
    pool = df[~df["Employee ID"].isin(tuned)].sample(n=200, random_state=SEED + 100)
    it = iter(pool.itertuples(index=False))

    id_t = ["Find employee {id}", "who is {id}", "Salary of {id}?", "Get me the details for {id} please", "{id} city"]
    name_t = ["Tell me about {n}", "Where is {n} based?", "{n} department", "What is the salary of {n}?",
              "Contact details for {n}"]
    for _ in range(50):
        r = next(it)
        q.append(Query("id_lookup", rng.choice(id_t).format(id=r[0]), ("row", r[0])))
    for _ in range(50):
        r = next(it)
        q.append(Query("name_lookup", rng.choice(name_t).format(n=r[1]), ("row", r[0])))
    for _ in range(30):
        r = next(it)
        text = f"Who does the number {r[6]} belong to?" if rng.random() < 0.5 else f"Which employee uses {r[5]}?"
        q.append(Query("reverse_lookup", text, ("row", r[0])))
    for _ in range(30):
        r = next(it)
        first, last = r[1].split(" ", 1)
        q.append(Query("typo_name", f"Tell me about {first} {_typo(last, rng)}", ("row", r[0])))
    for page, questions in HOLDOUT_POLICY.items():
        for text in questions:
            q.append(Query("policy", text, ("page", page)))
    for text in HOLDOUT_NEGATIVES:
        q.append(Query("unanswerable", text, None))
    return q


def make_aggregate_questions(df: pd.DataFrame, holdout: bool = False) -> list[dict]:
    if holdout:
        return make_holdout_aggregates(df)
    # the first held-out set (_seen_holdout_aggregates) exposed bugs that were
    # then fixed, so it now counts as tuning data
    return _tuning_aggregates(df) + _seen_holdout_aggregates(df)


def _seen_holdout_aggregates(df: pd.DataFrame) -> list[dict]:
    sal = df["Salary"].astype(float)
    out = []
    for dept in ["Engineering", "Finance", "Support"]:
        m = df["Department"] == dept
        out.append({"q": f"Count of staff in {dept}", "answer": int(m.sum())})
        out.append({"q": f"Mean salary for the {dept} team", "answer": round(float(sal[m].mean()), 2)})
        out.append({"q": f"Lowest salary in {dept}", "answer": float(sal[m].min())})
    for city in ["Mumbai", "Hyderabad", "Kolkata"]:
        m = df["City"] == city
        out.append({"q": f"Number of employees located in {city}", "answer": int(m.sum())})
        out.append({"q": f"What's the combined salary of the {city} office?", "answer": float(sal[m].sum())})
    out.append({"q": "How many staff are paid at least 120000?", "answer": int((sal >= 120000).sum())})
    out.append({"q": "Average salary across the company", "answer": round(float(sal.mean()), 2)})
    out.append({"q": "How many unique cities do employees work in?", "answer": df["City"].nunique()})
    out.append({"q": "Which department has the fewest employees?", "answer": df["Department"].value_counts().idxmin()})
    by = df.assign(S=sal).groupby("Department")["S"].sum().sort_values(ascending=False)
    out.append({"q": "Total salary per department", "answer": by.index[0], "kind": "top_group"})
    return out


def make_holdout_aggregates(df: pd.DataFrame) -> list[dict]:
    """Second held-out set, written after the table-engine fixes and run once."""
    sal = df["Salary"].astype(float)
    out = []
    for dept in ["Marketing", "Operations", "Legal"]:
        m = df["Department"] == dept
        out.append({"q": f"How big is the {dept} team?", "answer": int(m.sum()), "note": "no metric word"})
        out.append({"q": f"Typical (median) pay in {dept}", "answer": float(sal[m].median())})
        out.append({"q": f"Maximum salary among {dept} employees", "answer": float(sal[m].max())})
    for city in ["Pune", "Jaipur", "Delhi"]:
        m = df["City"] == city
        out.append({"q": f"Headcount in {city}?", "answer": int(m.sum()), "note": "no metric word"})
        out.append({"q": f"Sum of salaries for people in {city}", "answer": float(sal[m].sum())})
    m = (df["Department"] == "Finance") & (df["City"] == "Chennai")
    out.append({"q": "How many Finance employees work in Chennai?", "answer": int(m.sum())})
    out.append({"q": "How many employees make under 45000?", "answer": int((sal < 45000).sum())})
    out.append({"q": "What's the average pay in Bengaluru?", "answer": round(float(sal[df["City"] == "Bengaluru"].mean()), 2)})
    out.append({"q": "Which city has the most employees?", "answer": df["City"].value_counts().idxmax()})
    out.append({"q": "Number of distinct departments", "answer": df["Department"].nunique()})
    by = df.assign(S=sal).groupby("City")["S"].mean().sort_values(ascending=False)
    out.append({"q": "Average salary by city", "answer": by.index[0], "kind": "top_group"})
    return out


def _tuning_aggregates(df: pd.DataFrame) -> list[dict]:
    """Questions with ground truth computed directly with pandas."""
    rng = random.Random(SEED + 2)
    sal = df["Salary"].astype(float)
    out = []
    for dept in rng.sample(DEPARTMENTS, 5):
        m = df["Department"] == dept
        out.append({"q": f"How many employees are in {dept}?", "answer": int(m.sum())})
        out.append({"q": f"What is the average salary in {dept}?", "answer": round(float(sal[m].mean()), 2)})
        out.append({"q": f"What is the highest salary in the {dept} department?", "answer": float(sal[m].max())})
    for city in rng.sample(CITIES, 4):
        m = df["City"] == city
        out.append({"q": f"How many people work in {city}?", "answer": int(m.sum())})
        out.append({"q": f"Total salary for employees in {city}", "answer": float(sal[m].sum())})
    for dept, city in [(rng.choice(DEPARTMENTS), rng.choice(CITIES)) for _ in range(3)]:
        m = (df["Department"] == dept) & (df["City"] == city)
        out.append({"q": f"How many {dept} employees are based in {city}?", "answer": int(m.sum())})
    out.append({"q": "How many employees earn more than 100000?", "answer": int((sal > 100000).sum())})
    out.append({"q": "How many employees have a salary below 50000?", "answer": int((sal < 50000).sum())})
    out.append({"q": "What is the median salary?", "answer": float(sal.median())})
    out.append({"q": "Which department has the most employees?", "answer": df["Department"].value_counts().idxmax()})
    out.append({"q": "Which city has the fewest employees?", "answer": df["City"].value_counts().idxmin()})
    by_dept = df.assign(S=sal).groupby("Department")["S"].mean().sort_values(ascending=False)
    out.append({"q": "Average salary by department", "answer": by_dept.index[0], "kind": "top_group"})
    counts = df["City"].value_counts()
    out.append({"q": "Number of employees per city", "answer": counts.index[0], "kind": "top_group"})
    out.append({"q": "How many distinct departments are there?", "answer": df["Department"].nunique()})
    return out
