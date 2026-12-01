import { useLayoutEffect, useRef, useState } from 'react'
import { Check, Circle, Eye, EyeOff } from 'lucide-react'
import { HStack } from '@astryxdesign/core/HStack'
import { Icon } from '@astryxdesign/core/Icon'
import { IconButton } from '@astryxdesign/core/IconButton'
import { Text } from '@astryxdesign/core/Text'
import { TextInput } from '@astryxdesign/core/TextInput'
import { VStack } from '@astryxdesign/core/VStack'
import { VisuallyHidden } from '@astryxdesign/core/VisuallyHidden'
import { PASSWORD_RULES } from '../features/auth/passwordPolicy'

interface Props {
  label: string
  value: string
  onChange: (value: string) => void
  autoComplete?: 'current-password' | 'new-password' | 'off'
  htmlName?: string
  description?: string
  status?: { type: 'error' | 'warning' | 'success'; message?: string }
  isLabelHidden?: boolean
  isRequired?: boolean
  width?: number | string
  placeholder?: string
  /** What the toggle reveals, used in its accessible name ("Show password", "Show value"). */
  noun?: string
}

/**
 * Password / secret field with its own show-hide control. Each instance keeps its own
 * visibility state; toggling never clears the value and keeps the caret where it was.
 */
export function PasswordInput({ label, value, onChange, autoComplete = 'current-password', htmlName, description,
  status, isLabelHidden, isRequired, width = '100%', placeholder, noun = 'password' }: Props) {
  const [visible, setVisible] = useState(false)
  const wrapper = useRef<HTMLElement>(null)
  const toggle = () => {
    const input = wrapper.current?.querySelector('input')
    const start = input?.selectionStart ?? null
    const end = input?.selectionEnd ?? null
    const hadFocus = document.activeElement === input
    setVisible((v) => !v)
    // Restore caret/selection after React swaps the input type.
    requestAnimationFrame(() => {
      if (input && hadFocus && start !== null && end !== null) {
        input.focus()
        input.setSelectionRange(start, end)
      }
    })
  }
  const action = visible ? `Hide ${noun}` : `Show ${noun}`
  // The eye sits inside the input's own box. TextInput has no end slot, so the toggle is overlaid on the
  // <input> (measured, so labels/descriptions/errors above or below never shift it) and the input is padded.
  const [box, setBox] = useState<{ top: number; height: number } | null>(null)
  useLayoutEffect(() => {
    const root = wrapper.current
    const input = root?.querySelector('input')
    if (!root || !input) return
    input.style.paddingRight = '44px'
    const measure = () => {
      const r = root.getBoundingClientRect()
      const i = input.getBoundingClientRect()
      setBox({ top: i.top - r.top, height: i.height })
    }
    measure()
    const ro = new ResizeObserver(measure)
    ro.observe(root)
    ro.observe(input)
    return () => ro.disconnect()
  }, [])
  return (
    <VStack ref={wrapper} width={width} style={{ position: 'relative' }}>
      <TextInput
        label={label}
        isLabelHidden={isLabelHidden}
        description={description}
        status={status}
        isRequired={isRequired}
        type={visible ? 'text' : 'password'}
        value={value}
        onChange={onChange}
        autoComplete={autoComplete}
        htmlName={htmlName}
        placeholder={placeholder}
        width="100%"
        autoCapitalize="none"
        hasAutoCorrect={false}
        hasSpellCheck={false}
      />
      {box ? (
        <HStack vAlign="center" style={{ position: 'absolute', right: 4, top: box.top, height: box.height }}>
          <IconButton
            type="button"
            variant="ghost"
            size="sm"
            label={action}
            tooltip={action}
            icon={<Icon icon={visible ? EyeOff : Eye} />}
            onClick={toggle}
          />
        </HStack>
      ) : null}
    </VStack>
  )
}

/** Live checklist of the password policy; each rule reads as met / not met to screen readers. */
export function PasswordRequirements({ value }: { value: string }) {
  const metCount = PASSWORD_RULES.filter((r) => r.test(value)).length
  return (
    <VStack gap={1.5} padding={3} style={{
      background: 'var(--color-background-muted)',
      border: '1px solid var(--color-border)',
      borderRadius: '8px',
    }}>
      <HStack hAlign="between" vAlign="center">
        <Text type="supporting" weight="medium">Password requirements</Text>
        <Text type="supporting" hasTabularNumbers>{metCount}/{PASSWORD_RULES.length}</Text>
      </HStack>
      <VStack gap={1}>
        {PASSWORD_RULES.map((rule) => {
          const ok = rule.test(value)
          return (
            <HStack key={rule.id} gap={1.5} vAlign="center">
              <Icon icon={ok ? Check : Circle} size="xsm" color={ok ? 'success' : 'secondary'} />
              <Text type="supporting" color={ok ? 'primary' : 'secondary'}>
                {rule.label}
              </Text>
              <VisuallyHidden>{ok ? '(met)' : '(not met)'}</VisuallyHidden>
            </HStack>
          )
        })}
      </VStack>
    </VStack>
  )
}
