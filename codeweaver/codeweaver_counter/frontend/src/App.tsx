import React from 'react';
import Counter from './components/Counter';
import './styles/tailwind.css';

function App() {
  return (
    <div className="flex items-center justify-center h-screen bg-gray-100">
      <Counter />
    </div>
  );
}

export default App;