import { createRoot } from 'react-dom/client';
import { App } from './App.jsx';
import { FeedbackProvider } from './Feedback.jsx';

const root = createRoot(document.getElementById('react-root'));
root.render(<FeedbackProvider><App /></FeedbackProvider>);
