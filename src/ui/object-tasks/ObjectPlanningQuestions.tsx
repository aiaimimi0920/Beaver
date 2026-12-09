import type { PlanningQuestion } from "./planning-clarification";

interface Props {
  questions: readonly PlanningQuestion[];
  answerFor: (question: PlanningQuestion) => string;
  onAnswer: (question: PlanningQuestion, value: string) => void;
}

export function ObjectPlanningQuestions({
  questions,
  answerFor,
  onAnswer,
}: Props) {
  return (
    <>
      {questions.map((question) => (
        <fieldset key={question.id} className="object-task-editor-fields">
          <legend>{question.question ?? question.id}</legend>
          {question.options && question.options.length > 0 && (
            <>
              <p>选择方案只会填入答案，不会提交。</p>
              <ul aria-label="可选方案">
                {question.options.map((option, index) => (
                  <li key={index}>
                    <button
                      type="button"
                      onClick={() => onAnswer(question, option.label)}
                    >
                      {option.label}
                    </button>
                    {option.description && (
                      <p className="object-task-prompt">{option.description}</p>
                    )}
                  </li>
                ))}
              </ul>
            </>
          )}
          {question.recommended && (
            <p className="object-task-prompt">
              <strong>推荐：</strong>
              {question.recommended}
            </p>
          )}
          {question.reason && (
            <p className="object-task-prompt">
              <strong>推荐理由：</strong>
              {question.reason}
            </p>
          )}
          <label>
            回答（也可自行填写）
            <textarea
              maxLength={10000}
              value={answerFor(question)}
              onChange={(event) =>
                onAnswer(question, event.currentTarget.value)
              }
            />
          </label>
        </fieldset>
      ))}
    </>
  );
}
