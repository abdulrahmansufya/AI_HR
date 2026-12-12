
from crewai import Agent, Process, Task, Crew
from crewai.project import CrewBase, agent, crew, task

from core.tools import basic_llm


@CrewBase
class AnswerEvaluationCrew:

    agents_config = "config/agents.yaml"
    tasks_config = "config/tasks.yaml"

    @agent
    def answer_evaluator(self) -> Agent:
        return Agent(
            config=self.agents_config["answer_evaluator"],
            verbose=True,
            llm=basic_llm,
        )

    @task
    def evaluate_answers_task(self) -> Task:
        return Task(
            config=self.tasks_config["evaluate_answers_task"],
        )

    @crew
    def crew(self) -> Crew:
        return Crew(
            agents=self.agents,
            tasks=self.tasks,
            process=Process.sequential,
            verbose=True,
        )
