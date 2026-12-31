/**
 * TimeframeSelector — Crisp Segmented Timeframe Control
 */

import { useSelector, useDispatch } from 'react-redux';
import { selectViewTimeframe, selectTimeframes, setViewTimeframe } from '../store/uiSlice';

export const TimeframeSelector = () => {
    const dispatch = useDispatch();
    const activeTimeframe = useSelector(selectViewTimeframe);
    const timeframes = useSelector(selectTimeframes);

    return (
        <div className="segmented-control">
            {timeframes.map((tf) => (
                <button
                    key={tf}
                    onClick={() => dispatch(setViewTimeframe(tf))}
                    className={`segmented-btn font-mono text-[11px] px-2 py-0.5 ${
                        activeTimeframe === tf ? 'active' : ''
                    }`}
                >
                    {tf}
                </button>
            ))}
        </div>
    );
};
