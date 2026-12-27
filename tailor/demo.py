"""Made-up sample data, so the whole app can be tried without an API key.

The person, the company and the links are all fictional.
"""
from .schemas import (BulletEdit, CompanyWork, Education, Experience, Job, Project, ProjectIdea, ProjectMatch,
                      Research, Resume, TailorPlan)

RESUME = Resume(
    name="Sample Candidate", email="sample@example.com", phone="+00 00000 00000", links=["github.com/example"],
    summary="Final-year student interested in data science.",
    skills=["Python", "SQL", "Pandas", "scikit-learn", "TensorFlow", "HTML", "Git"],
    experience=[Experience(role="Data Intern", company="Example Retail Co", dates="May 2026 - Jul 2026", bullets=[
        "Cleaned sales data from 12 stores using Python and Pandas",
        "Made weekly reports for the operations team with SQL"])],
    projects=[
        Project(name="Movie Recommender", tech=["Python", "scikit-learn"], dates="2025", bullets=[
            "Built a recommender on 100,000 ratings using collaborative filtering"]),
        Project(name="Machine Fault Detector", tech=["Python", "TensorFlow"], dates="2026", bullets=[
            "Trained a neural network on vibration sensor data to find faulty motors",
            "Reached 91% accuracy on the test set"])],
    education=[Education(degree="B.Tech, Computer Science", school="Example University", dates="2023 - 2027",
                         details="")],
    extras=["Completed an online course in machine learning"])

JOB = Job(
    title="Machine Learning Engineer (Graduate)", company="Northwind Aerosystems (fictional)", location="Bengaluru",
    must_have=["Python", "Machine Learning", "SQL", "Time series", "Docker"],
    nice_to_have=["TensorFlow", "Predictive maintenance", "AWS"],
    responsibilities=["Build models that predict equipment faults from sensor data",
                      "Work with engineers to put models into use"],
    other_requirements=["Bachelor's degree in computer science or similar"],
    unclear=["The application deadline is cut off at the bottom of the photo"])

RESEARCH = Research(
    company_summary="Northwind Aerosystems is a fictional maker of aircraft parts, used here as sample data.",
    role_insights=["The team works on sensor data from equipment in service.",
                   "The posting values people who can explain model results to engineers."],
    company_work=[CompanyWork(
        name="EngineWatch", what_it_is="A monitoring service that warns airlines about parts likely to fail.",
        relevance_to_role="This role builds the fault prediction models behind it.",
        skills_used=["Time series", "Machine Learning"], source_url="https://example.com/enginewatch")],
    project_matches=[ProjectMatch(
        project_name="Machine Fault Detector", company_work="EngineWatch",
        connection="Both use sensor readings to find failing equipment early.",
        talking_point="I trained a model on vibration data to find faulty motors, which is a smaller version of the "
                      "problem EngineWatch solves.",
        strength="strong", source_url="https://example.com/enginewatch")],
    project_ideas=[ProjectIdea(
        title="Remaining useful life predictor",
        what_to_build="Predict how many cycles an engine has left using NASA's public turbofan dataset.",
        why_it_interests_them="It is the same type of problem as EngineWatch.",
        skills=["Time series", "Docker"])],
    not_found=["Team size"])

PLAN = TailorPlan(
    summary="Final-year computer science student with hands-on machine learning experience, including a fault "
            "detector trained on vibration sensor data.",
    skills_order=["Python", "SQL", "TensorFlow", "scikit-learn", "Pandas", "Git", "HTML"],
    project_order=["Machine Fault Detector", "Movie Recommender"],
    edits=[
        BulletEdit(bullet_id="P2.1",
                   new_text="Trained a TensorFlow neural network on vibration sensor data to detect faulty motors",
                   reason="Names the tool and puts sensor data up front, as the job does."),
        BulletEdit(bullet_id="E1.1",
                   new_text="Led cleaning of sales data from 15 stores using Python, Pandas and Docker",
                   reason="Deliberately bad example: it shows how the app catches invented claims.")])

LETTER = """Your Machine Learning Engineer role is about predicting equipment faults from sensor data. For my Machine Fault Detector project I trained a TensorFlow neural network on vibration sensor data to find faulty motors, and it reached 91% accuracy on the test set.

Clean data mattered in my internship at Example Retail Co, where I cleaned sales data from 12 stores using Python and Pandas and made weekly reports for the operations team with SQL. I also built a movie recommender on 100,000 ratings using collaborative filtering.

EngineWatch interests me because it works on a larger version of the problem I tried to solve with motors: spotting a part that is about to fail before it does. I would like to talk about how I could help with it."""
