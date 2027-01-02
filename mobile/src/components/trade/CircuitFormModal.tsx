import { useEffect, useState } from "react";
import {
  KeyboardAvoidingView,
  Modal,
  Platform,
  ScrollView,
  View,
} from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { Button } from "../ui/Button";
import { FormField } from "../ui/FormField";
import { Header } from "../ui/Header";
import { Text } from "../ui/Text";
import { type CertificateCircuit } from "../../api/certificates";

export type CircuitFormModalProps = {
  visible: boolean;
  initial?: CertificateCircuit | null;
  onSave: (circuit: CertificateCircuit) => void;
  onCancel: () => void;
};

const emptyCircuit = (): CertificateCircuit => ({
  circuitReference: "",
  description: "",
  protectiveDevice: "",
  ratingAmps: "",
  zsOhms: "",
  insulationResistanceMegohms: "",
  polarityVerified: null,
  rcdTripMs: "",
  notes: "",
});

export function CircuitFormModal({
  visible,
  initial,
  onSave,
  onCancel,
}: CircuitFormModalProps) {
  const insets = useSafeAreaInsets();
  const [circuit, setCircuit] = useState<CertificateCircuit>(
    initial ?? emptyCircuit()
  );
  const isEditing = Boolean(initial);

  useEffect(() => {
    if (visible) {
      setCircuit(initial ?? emptyCircuit());
    }
  }, [visible, initial]);

  const update = (patch: Partial<CertificateCircuit>) => {
    setCircuit((current) => ({ ...current, ...patch }));
  };

  const [error, setError] = useState<string | null>(null);

  const handleSave = () => {
    const texts = [
      circuit.circuitReference, circuit.description, circuit.protectiveDevice,
      circuit.ratingAmps, circuit.zsOhms, circuit.insulationResistanceMegohms,
      circuit.rcdTripMs, circuit.notes,
    ];
    if (!texts.some((t) => t.trim()) && circuit.polarityVerified == null) {
      setError("Enter at least the circuit reference or description — an empty circuit can't be saved.");
      return;
    }
    setError(null);
    onSave(circuit);
    setCircuit(emptyCircuit());
  };

  const handleCancel = () => {
    onCancel();
    setCircuit(emptyCircuit());
  };

  return (
    <Modal visible={visible} animationType="slide" onRequestClose={handleCancel}>
      <View
        className="flex-1 bg-white px-5"
        style={{
          paddingTop: insets.top + 16,
          paddingBottom: insets.bottom + 24,
        }}
      >
        <Header
          title={isEditing ? "Edit circuit" : "Add circuit"}
          onBack={handleCancel}
        />
        <KeyboardAvoidingView
          style={{ flex: 1 }}
          behavior={Platform.OS === "ios" ? "padding" : undefined}
        >
          <ScrollView
            className="flex-1"
            contentContainerClassName="gap-3 pb-4"
            keyboardShouldPersistTaps="handled"
          >
            <FormField
              label="Circuit reference"
              value={circuit.circuitReference}
              onChangeText={(text) => update({ circuitReference: text })}
              testID="circuit-form-reference"
            />
            <FormField
              label="Circuit description"
              value={circuit.description}
              onChangeText={(text) => update({ description: text })}
              testID="circuit-form-description"
            />
            <FormField
              label="Protective device"
              value={circuit.protectiveDevice}
              onChangeText={(text) => update({ protectiveDevice: text })}
              testID="circuit-form-device"
            />
            <FormField
              label="Rating (A)"
              value={circuit.ratingAmps}
              onChangeText={(text) => update({ ratingAmps: text })}
              keyboardType="number-pad"
              testID="circuit-form-rating"
            />
            <FormField
              label="Zs (ohms)"
              value={circuit.zsOhms}
              onChangeText={(text) => update({ zsOhms: text })}
              keyboardType="decimal-pad"
              testID="circuit-form-zs"
            />
            <FormField
              label="Insulation resistance (Mohms)"
              value={circuit.insulationResistanceMegohms}
              onChangeText={(text) =>
                update({ insulationResistanceMegohms: text })
              }
              keyboardType="number-pad"
              testID="circuit-form-ir"
            />
            <FormField
              label="RCD trip time (ms)"
              value={circuit.rcdTripMs}
              onChangeText={(text) => update({ rcdTripMs: text })}
              keyboardType="number-pad"
              testID="circuit-form-rcd"
            />
            <FormField
              label="Circuit notes"
              value={circuit.notes}
              onChangeText={(text) => update({ notes: text })}
              multiline
              numberOfLines={3}
              testID="circuit-form-notes"
            />
          </ScrollView>
          {error && (
            <Text testID="circuit-form-error" variant="caption" color="warning">
              {error}
            </Text>
          )}
          <View className="gap-3 pt-2">
            <Button
              testID="circuit-form-save"
              title={isEditing ? "Save circuit" : "Add circuit"}
              onPress={handleSave}
            />
            <Button
              testID="circuit-form-cancel"
              title="Cancel"
              variant="outline"
              onPress={handleCancel}
            />
          </View>
        </KeyboardAvoidingView>
      </View>
    </Modal>
  );
}
