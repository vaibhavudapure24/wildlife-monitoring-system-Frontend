const SUGGESTED_QUESTIONS = [
  'Guide me step by step on how to use this system',
  'What is my battery status and is it safe?',
  'Which wildlife animals were detected today?',
  'Is PX4 connected and is ROS 2 running?',
  'How to fix and connect the Google Gemini API key?',
  'Prepare me for my final-year project Viva Q&A',
];

export function SuggestedQuestions({
  onSelect,
  disabled,
}: {
  onSelect: (question: string) => void;
  disabled?: boolean;
}) {
  return (
    <div className="flex flex-wrap gap-1.5">
      {SUGGESTED_QUESTIONS.map((q) => (
        <button
          key={q}
          type="button"
          disabled={disabled}
          onClick={() => onSelect(q)}
          className="text-left text-[11px] rounded-lg border border-slate-700/80 bg-slate-900/70 hover:border-emerald-500/50 hover:bg-emerald-500/10 px-2.5 py-1 text-slate-300 transition disabled:opacity-50"
        >
          {q}
        </button>
      ))}
    </div>
  );
}
